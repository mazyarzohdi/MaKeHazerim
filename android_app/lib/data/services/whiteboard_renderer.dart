import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/painting.dart';

import '../../core/utils/persian_utils.dart';

const List<String> _imageExtensions = <String>[
  '.png',
  '.jpg',
  '.jpeg',
  '.gif',
  '.webp',
  '.bmp',
  '.jfif',
  '.tif',
  '.tiff',
];

const int nsPktAudio = 3;
const int nsPktVideo = 4;

/// Normalize Adobe Connect AMF0 numeric/string IDs (`15.0`, `15`, `'15.0'`, `'15'`) -> `'15'`.
String normalizeAcId(dynamic val) {
  if (val == null || val is bool) return '';
  if (val is int) return '$val';
  if (val is double) {
    if (val.isNaN || val.isInfinite) return '';
    return val == val.truncateToDouble() ? '${val.toInt()}' : '$val';
  }
  final s = val.toString().trim();
  if (s.isEmpty) return '';
  final low = s.toLowerCase();
  if (low == 'none' || low == 'null' || low == 'undefined' || low == 'nan') return '';
  if (RegExp(r'^-?\d+\.0+$').hasMatch(s)) {
    return s.split('.').first;
  }
  return s;
}

bool isImageFilename(String name) {
  final low = name.trim().toLowerCase().split('?').first;
  return _imageExtensions.any((ext) => low.endsWith(ext));
}

bool isPdfFilename(String name) {
  final low = name.trim().toLowerCase().split('?').first;
  return low.endsWith('.pdf');
}

String? detectImageMime(Uint8List raw) {
  if (raw.length < 8) return null;
  if (raw[0] == 0x89 &&
      raw[1] == 0x50 &&
      raw[2] == 0x4E &&
      raw[3] == 0x47 &&
      raw[4] == 0x0D &&
      raw[5] == 0x0A &&
      raw[6] == 0x1A &&
      raw[7] == 0x0A) {
    return 'image/png';
  }
  if (raw[0] == 0xFF && raw[1] == 0xD8 && raw[2] == 0xFF) {
    return 'image/jpeg';
  }
  if (raw[0] == 0x47 && raw[1] == 0x49 && raw[2] == 0x46 && raw[3] == 0x38) {
    return 'image/gif';
  }
  if (raw.length >= 12 &&
      raw[0] == 0x52 &&
      raw[1] == 0x49 &&
      raw[2] == 0x46 &&
      raw[3] == 0x46 &&
      raw[8] == 0x57 &&
      raw[9] == 0x45 &&
      raw[10] == 0x42 &&
      raw[11] == 0x50) {
    return 'image/webp';
  }
  if (raw[0] == 0x42 && raw[1] == 0x4D) {
    return 'image/bmp';
  }
  return null;
}

bool isPdfBytes(Uint8List raw) {
  return raw.length >= 5 &&
      raw[0] == 0x25 &&
      raw[1] == 0x50 &&
      raw[2] == 0x44 &&
      raw[3] == 0x46 &&
      raw[4] == 0x2D;
}

Map<String, String> parsePdfMemento(dynamic memento) {
  final out = <String, String>{};
  if (memento is! String || memento.isEmpty) return out;
  for (final part in memento.split('|')) {
    final idx = part.indexOf('-');
    if (idx <= 0) continue;
    final k = part.substring(0, idx);
    final v = part.substring(idx + 1);
    if (k.isNotEmpty) out[k] = v;
  }
  return out;
}

/// Extract 1-based page number from an Adobe Connect `_pdfContent8` memento string (`|tPgNum-14|...` -> 15).
int extractPdfPageFromMemento(dynamic memento, {int defaultPage = 1}) {
  final parsed = parsePdfMemento(memento);
  for (final key in const ['tPgNum', 'pgNum', 'page', 'currentPage']) {
    final raw = parsed[key];
    if (raw != null) {
      final numVal = double.tryParse(raw);
      if (numVal != null && !numVal.isNaN) {
        final i = numVal.toInt();
        if (key == 'tPgNum') return math.max(1, i + 1);
        return math.max(1, i);
      }
    }
  }
  return math.max(1, defaultPage);
}

/// Parse Adobe Connect binary WebSocket NetStream packet:
///   byte 0       : pktType (3 = AUDIO, 4 = VIDEO)
///   bytes 1..4   : big-endian int32 timestamp
///   bytes 5..8   : big-endian int32 nsId length
///   bytes 9..9+L : ASCII nsId string (e.g. 'nsID_1')
///   bytes 9+L..  : raw FLV media tag payload
({int pktType, int timestamp, String nsId, Uint8List payload})? parseWsBinaryNsPacket(
  Uint8List raw,
) {
  if (raw.length < 10) return null;
  final pktType = raw[0];
  final bd = ByteData.sublistView(raw);
  final ts = bd.getInt32(1, Endian.big);
  final nsLen = bd.getInt32(5, Endian.big);
  if (nsLen <= 0 || nsLen > 256 || (9 + nsLen) >= raw.length) return null;
  final nsId = ascii.decode(raw.sublist(9, 9 + nsLen), allowInvalid: true);
  final payload = Uint8List.sublistView(raw, 9 + nsLen);
  return (pktType: pktType, timestamp: ts, nsId: nsId, payload: payload);
}

Color _parseAcColor(dynamic val, Color fallback) {
  if (val == null) return fallback;
  if (val is num) {
    final iv = val.toInt() & 0xFFFFFF;
    return Color(0xFF000000 | iv);
  }
  var s = val.toString().trim();
  if (s.startsWith('#')) {
    s = s.substring(1);
  } else if (s.toLowerCase().startsWith('0x')) {
    s = s.substring(2);
  }
  if (s.length == 6) {
    final iv = int.tryParse(s, radix: 16);
    if (iv != null) return Color(0xFF000000 | (iv & 0xFFFFFF));
  }
  final d = double.tryParse(s);
  if (d != null && !d.isNaN) {
    return Color(0xFF000000 | (d.toInt() & 0xFFFFFF));
  }
  return fallback;
}

String _stripWbHtml(String raw) {
  final withNl = raw.replaceAll(RegExp(r'<br\s*/?>', caseSensitive: false), '\n');
  final stripped = withNl.replaceAll(RegExp(r'<[^>]+>'), '');
  return decodeHtmlEntities(stripped).trim();
}

double _toDouble(dynamic v, [double fallback = 0.0]) {
  if (v is num) return v.toDouble();
  return double.tryParse(v?.toString() ?? '') ?? fallback;
}

/// Renders Adobe Connect `WB8` SharedObject shapes onto either a crisp white canvas
/// or composited over a PDF slide / shared image (`wbCTID` overlay) into PNG bytes.
///
/// Faithfully implements the official Adobe Connect HTML5 client coordinate spec:
///   - `pts` entries are normalized `[0..1]` fractions of shape `(width, height)`
///   - `newpencil` / `marker` render semi-transparently as highlighter strokes
///   - `line` uses `basePercentX/Y`, `headPercentX/Y`, and optional `arrows`
class WhiteboardCanvasRenderer {
  WhiteboardCanvasRenderer({
    this.defaultWidth = 960,
    this.defaultHeight = 720,
  });

  final int defaultWidth;
  final int defaultHeight;
  final Map<String, Map<String, dynamic>> _shapes = <String, Map<String, dynamic>>{};

  void clear() => _shapes.clear();

  void setShape(String shapeId, Map<String, dynamic>? data) {
    if (data == null) {
      _shapes.remove(shapeId);
    } else {
      _shapes[shapeId] = Map<String, dynamic>.from(data);
    }
  }

  int get shapeCount => _shapes.length;

  Future<({bool ok, Uint8List bytes, int width, int height})> render({
    Uint8List? backgroundBytes,
  }) async {
    ui.Image? bgImage;
    try {
      int outW = defaultWidth;
      int outH = defaultHeight;
      if (backgroundBytes != null && backgroundBytes.isNotEmpty) {
        final codec = await ui.instantiateImageCodec(backgroundBytes);
        final frame = await codec.getNextFrame();
        bgImage = frame.image;
        outW = bgImage.width;
        outH = bgImage.height;
      }

      // Compute vector coordinate space (Adobe Connect default 800x600, expanded dynamically if shapes exceed)
      var baseW = 800.0;
      var baseH = 600.0;
      final shapes = _shapes.values.toList();
      for (final sh in shapes) {
        final rx = _toDouble(sh['x']) + math.max(0.0, _toDouble(sh['w'] ?? sh['width']));
        final ry = _toDouble(sh['y']) + math.max(0.0, _toDouble(sh['h'] ?? sh['height']));
        if (rx > baseW) baseW = rx;
        if (ry > baseH) baseH = ry;
      }

      final sx = outW / math.max(1.0, baseW);
      final sy = outH / math.max(1.0, baseH);

      final recorder = ui.PictureRecorder();
      final canvas = Canvas(
        recorder,
        Rect.fromLTWH(0, 0, outW.toDouble(), outH.toDouble()),
      );

      if (bgImage != null) {
        canvas.drawImage(bgImage, Offset.zero, Paint());
      } else {
        canvas.drawRect(
          Rect.fromLTWH(0, 0, outW.toDouble(), outH.toDouble()),
          Paint()..color = const Color(0xFFFFFFFF),
        );
      }

      shapes.sort((a, b) => _toDouble(a['depth']).compareTo(_toDouble(b['depth'])));

      for (final sh in shapes) {
        final stype = (sh['type'] ?? '').toString().trim().toLowerCase();
        final x = _toDouble(sh['x']) * sx;
        final y = _toDouble(sh['y']) * sy;
        final rawW = _toDouble(sh['w'] ?? sh['width']);
        final rawH = _toDouble(sh['h'] ?? sh['height']);
        final sw = rawW * sx;
        final shH = rawH * sy;

        var alphaF = _toDouble(sh['alpha'], 1.0);
        if (alphaF > 1.0) alphaF = math.min(1.0, alphaF / 100.0);
        if (stype == 'newpencil' && alphaF > 0.5) {
          alphaF = 0.42;
        } else if (stype == 'marker' && alphaF >= 0.99) {
          alphaF = 0.45;
        }
        alphaF = alphaF.clamp(0.06, 1.0);

        final strokeBase = _parseAcColor(sh['strokeCol'], const Color(0xFFDC2626));
        final strokeColor = strokeBase.withValues(alpha: alphaF);

        final fillRaw = sh['fillCol'];
        final fillStr = fillRaw?.toString().trim().toLowerCase() ?? '';
        final hasFill = fillRaw != null &&
            fillStr.isNotEmpty &&
            fillStr != '-1' &&
            fillStr != 'none' &&
            fillStr != 'transparent';
        final fillColor = hasFill
            ? _parseAcColor(fillRaw, const Color(0xFFFFFFFF)).withValues(alpha: alphaF)
            : null;

        final lw = math.max(1.5, _toDouble(sh['strokeWeight'], 2.0) * math.max(sx, sy));

        final strokePaint = Paint()
          ..color = strokeColor
          ..style = PaintingStyle.stroke
          ..strokeWidth = lw
          ..strokeCap = stype == 'marker' ? StrokeCap.square : StrokeCap.round
          ..strokeJoin = StrokeJoin.round
          ..isAntiAlias = true;

        final fillPaint = fillColor == null
            ? null
            : (Paint()
              ..color = fillColor
              ..style = PaintingStyle.fill
              ..isAntiAlias = true);

        final pts = sh['pts'];
        if (pts is List && pts.length >= 2) {
          final rawPairs = <({double x, double y})>[];
          if (pts.first is Map) {
            for (final pt in pts) {
              if (pt is Map && pt.containsKey('x') && pt.containsKey('y')) {
                rawPairs.add((x: _toDouble(pt['x']), y: _toDouble(pt['y'])));
              }
            }
          } else {
            for (var i = 0; i + 1 < pts.length; i += 2) {
              rawPairs.add((x: _toDouble(pts[i]), y: _toDouble(pts[i + 1])));
            }
          }
          if (rawPairs.isNotEmpty) {
            var maxAbs = 0.0;
            for (final pt in rawPairs) {
              maxAbs = math.max(maxAbs, math.max(pt.x.abs(), pt.y.abs()));
            }
            final isNormalized = maxAbs <= 1.05 && (rawW.abs() > 2.0 || rawH.abs() > 2.0);
            final offsets = <Offset>[];
            if (isNormalized) {
              for (final pt in rawPairs) {
                offsets.add(Offset(x + pt.x * sw, y + pt.y * shH));
              }
            } else {
              for (final pt in rawPairs) {
                offsets.add(Offset(x + pt.x * sx, y + pt.y * sy));
              }
            }
            if (offsets.length >= 2) {
              final path = Path()..moveTo(offsets.first.dx, offsets.first.dy);
              for (var i = 1; i < offsets.length; i++) {
                path.lineTo(offsets[i].dx, offsets[i].dy);
              }
              canvas.drawPath(path, strokePaint);
            } else if (offsets.length == 1) {
              canvas.drawCircle(
                offsets.first,
                math.max(2.0, lw / 2.0),
                Paint()..color = strokeColor,
              );
            }
          }
        } else if (stype.contains('ellipse') || stype.contains('circle')) {
          final rect = Rect.fromLTRB(
            math.min(x, x + sw),
            math.min(y, y + shH),
            math.max(x, x + sw),
            math.max(y, y + shH),
          );
          if (fillPaint != null) canvas.drawOval(rect, fillPaint);
          canvas.drawOval(rect, strokePaint);
        } else if (stype.contains('rect')) {
          final rect = Rect.fromLTRB(
            math.min(x, x + sw),
            math.min(y, y + shH),
            math.max(x, x + sw),
            math.max(y, y + shH),
          );
          if (stype.contains('round')) {
            final rrect = RRect.fromRectAndRadius(rect, Radius.circular(math.max(4.0, 10.0 * sx)));
            if (fillPaint != null) canvas.drawRRect(rrect, fillPaint);
            canvas.drawRRect(rrect, strokePaint);
          } else {
            if (fillPaint != null) canvas.drawRect(rect, fillPaint);
            canvas.drawRect(rect, strokePaint);
          }
        } else if (stype.contains('line') || stype.contains('arrow')) {
          Offset p0;
          Offset p1;
          if (sh['basePercentX'] != null && sh['headPercentX'] != null) {
            p0 = Offset(
              x + _toDouble(sh['basePercentX']) * sw,
              y + _toDouble(sh['basePercentY']) * shH,
            );
            p1 = Offset(
              x + _toDouble(sh['headPercentX'], 1.0) * sw,
              y + _toDouble(sh['headPercentY'], 1.0) * shH,
            );
          } else {
            p0 = Offset(x, y);
            p1 = Offset(x + sw, y + shH);
          }
          canvas.drawLine(p0, p1, strokePaint);
          final arrows = (sh['arrows'] ?? '').toString().toLowerCase();
          if (arrows.contains('bi')) {
            _drawArrowHead(canvas, p1, p0, strokeColor, lw);
            _drawArrowHead(canvas, p0, p1, strokeColor, lw);
          } else if (arrows.contains('arrow') && !arrows.contains('no')) {
            _drawArrowHead(canvas, p1, p0, strokeColor, lw);
          }
        }

        final txt = _stripWbHtml((sh['text'] ?? sh['htmlText'] ?? '').toString());
        if (txt.isNotEmpty) {
          final tp = TextPainter(
            text: TextSpan(
              text: txt,
              style: TextStyle(
                color: strokeBase,
                fontSize: math.max(12.0, 16.0 * sy),
                fontWeight: FontWeight.w600,
              ),
            ),
            textDirection: isMostlyLtr(txt) ? TextDirection.ltr : TextDirection.rtl,
          )..layout(maxWidth: math.max(80.0, outW - x - 8));
          tp.paint(canvas, Offset(x + 4, y + 4));
        }
      }

      final picture = recorder.endRecording();
      final outImage = await picture.toImage(outW, outH);
      final byteData = await outImage.toByteData(format: ui.ImageByteFormat.png);
      outImage.dispose();
      picture.dispose();
      if (byteData == null) {
        return (ok: false, bytes: Uint8List(0), width: 0, height: 0);
      }
      return (
        ok: true,
        bytes: byteData.buffer.asUint8List(),
        width: outW,
        height: outH,
      );
    } catch (_) {
      return (ok: false, bytes: Uint8List(0), width: 0, height: 0);
    } finally {
      bgImage?.dispose();
    }
  }

  void _drawArrowHead(Canvas canvas, Offset tip, Offset from, Color color, double lw) {
    final ang = math.atan2(tip.dy - from.dy, tip.dx - from.dx);
    final headLen = math.max(10.0, lw * 3.4);
    const spread = math.pi / 6.5;
    final p1 = Offset(
      tip.dx - headLen * math.cos(ang - spread),
      tip.dy - headLen * math.sin(ang - spread),
    );
    final p2 = Offset(
      tip.dx - headLen * math.cos(ang + spread),
      tip.dy - headLen * math.sin(ang + spread),
    );
    final path = Path()
      ..moveTo(tip.dx, tip.dy)
      ..lineTo(p1.dx, p1.dy)
      ..lineTo(p2.dx, p2.dy)
      ..close();
    canvas.drawPath(
      path,
      Paint()
        ..color = color
        ..style = PaintingStyle.fill
        ..isAntiAlias = true,
    );
  }
}
