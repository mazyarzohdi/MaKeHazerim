import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import '../../core/utils/persian_utils.dart';
import '../../data/services/http_cookie_client.dart';
import '../models/app_models.dart';

const Map<String, int> _dayMap = <String, int>{
  'شنبه': 0,
  'یکشنبه': 1,
  'دوشنبه': 2,
  'سهشنبه': 3,
  'چهارشنبه': 4,
  'پنجشنبه': 5,
  'جمعه': 6,
};

final RegExp _slotRe = RegExp(
  r'(چهار\s*شنبه|پنج\s*شنبه|یک\s*شنبه|دو\s*شنبه|سه\s*شنبه|جمعه|شنبه)'
  r'[^\d\n]{0,20}?'
  r'(?:از\s*ساعت|از|ساعت)?\s*'
  r'(\d{1,2})(?:\s*[:.]\s*(\d{2}))?'
  r'\s*(?:تا|الی|لغایت|-|–|—)\s*'
  r'(?:ساعت\s*)?'
  r'(\d{1,2})(?:\s*[:.]\s*(\d{2}))?',
  caseSensitive: false,
);

List<ClassSlot> parseScheduleText(String rawText) {
  final norm = normalizeFa(decodeHtmlEntities(rawText));
  final slots = <ClassSlot>[];
  final seen = <String>{};

  for (final m in _slotRe.allMatches(norm)) {
    final dayRaw = (m.group(1) ?? '').replaceAll(RegExp(r'\s+'), '');
    final weekday = _dayMap[dayRaw];
    if (weekday == null) continue;
    final sh = int.tryParse(m.group(2) ?? '') ?? -1;
    final sm = int.tryParse(m.group(3) ?? '0') ?? 0;
    final eh = int.tryParse(m.group(4) ?? '') ?? -1;
    final em = int.tryParse(m.group(5) ?? '0') ?? 0;
    if (sh < 0 || sh > 23 || sm < 0 || sm > 59 || eh < 0 || eh > 23 || em < 0 || em > 59) {
      continue;
    }
    if ((eh * 60 + em) <= (sh * 60 + sm)) continue;
    final key = '$weekday:$sh:$sm:$eh:$em';
    if (!seen.add(key)) continue;
    slots.add(ClassSlot(
      weekday: weekday,
      startHour: sh,
      startMin: sm,
      endHour: eh,
      endMin: em,
      raw: (m.group(0) ?? '').trim(),
    ));
  }
  return slots;
}

({List<ActiveOccurrence> active, ActiveOccurrence? next}) evaluateSchedule(
  List<CourseInfo> courses,
  DateTime iranNow, {
  int preJoinMinutes = 2,
}) {
  final todayIran = dartWeekdayToIran(iranNow.weekday);
  final lead = Duration(minutes: preJoinMinutes);
  final active = <ActiveOccurrence>[];
  final upcoming = <ActiveOccurrence>[];

  for (final course in courses) {
    for (final slot in course.slots) {
      final deltaDays = (slot.weekday - todayIran) % 7;
      final offsets = deltaDays == 0 ? <int>[0, 7] : <int>[deltaDays];
      for (final offsetDays in offsets) {
        final base = DateTime.utc(iranNow.year, iranNow.month, iranNow.day)
            .add(Duration(days: offsetDays));
        final startDt = DateTime.utc(
          base.year,
          base.month,
          base.day,
          slot.startHour,
          slot.startMin,
        );
        final endDt = DateTime.utc(
          base.year,
          base.month,
          base.day,
          slot.endHour,
          slot.endMin,
        );
        final joinAt = startDt.subtract(lead);
        if (!joinAt.isBefore(endDt)) continue;

        final nowAsUtc = DateTime.utc(
          iranNow.year,
          iranNow.month,
          iranNow.day,
          iranNow.hour,
          iranNow.minute,
          iranNow.second,
          iranNow.millisecond,
        );
        final secsUntil = startDt.difference(nowAsUtc).inMilliseconds / 1000.0;

        if (!nowAsUtc.isBefore(joinAt) && nowAsUtc.isBefore(endDt)) {
          active.add(ActiveOccurrence(
            course: course,
            slot: slot,
            startDt: startDt,
            endDt: endDt,
            secondsUntilStart: secsUntil,
            isActive: true,
          ));
        } else if (joinAt.isAfter(nowAsUtc)) {
          upcoming.add(ActiveOccurrence(
            course: course,
            slot: slot,
            startDt: startDt,
            endDt: endDt,
            secondsUntilStart: secsUntil,
            isActive: false,
          ));
        }
      }
    }
  }

  active.sort((a, b) {
    final cmp = b.startDt.compareTo(a.startDt);
    return cmp != 0 ? cmp : b.course.courseId.compareTo(a.course.courseId);
  });
  upcoming.sort((a, b) => a.startDt.compareTo(b.startDt));
  return (active: active, next: upcoming.isNotEmpty ? upcoming.first : null);
}

class IranClock {
  final Stopwatch _watch = Stopwatch()..start();
  double? _anchorEpochUtcSec;
  double _anchorMonoSec = 0;
  double _lastSyncMonoSec = -9999;

  String source = 'ساعت سیستم';
  bool synced = false;

  void update(DateTime utcDt, String src, bool isSynced) {
    _anchorEpochUtcSec = utcDt.toUtc().millisecondsSinceEpoch / 1000.0;
    _anchorMonoSec = _watch.elapsedMilliseconds / 1000.0;
    _lastSyncMonoSec = _anchorMonoSec;
    source = src;
    synced = isSynced;
  }

  /// Returns current Iran Standard Time (UTC+03:30) as a DateTime whose fields
  /// (.year, .month, .day, .hour, .minute, .second) represent Tehran wall-clock time.
  DateTime nowIran() {
    final utcMs = _anchorEpochUtcSec == null
        ? DateTime.now().toUtc().millisecondsSinceEpoch
        : ((_anchorEpochUtcSec! +
                    ((_watch.elapsedMilliseconds / 1000.0) - _anchorMonoSec)) *
                1000)
            .round();
    return DateTime.fromMillisecondsSinceEpoch(utcMs, isUtc: true)
        .add(const Duration(hours: 3, minutes: 30));
  }

  double nowEpochSeconds() {
    if (_anchorEpochUtcSec == null) {
      return DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
    }
    return _anchorEpochUtcSec! +
        ((_watch.elapsedMilliseconds / 1000.0) - _anchorMonoSec);
  }

  bool needsResync({double intervalSeconds = 900.0}) {
    if (!synced || _anchorEpochUtcSec == null) return true;
    return ((_watch.elapsedMilliseconds / 1000.0) - _lastSyncMonoSec) >= intervalSeconds;
  }

  Future<void> syncNow({String? extraHttpUrl}) async {
    for (final host in const ['ir.pool.ntp.org', 'ntp.day.ir']) {
      final dt = await _querySntpUtc(host);
      if (dt != null) {
        update(dt, 'NTP ($host)', true);
        return;
      }
    }

    final client = HttpCookieClient();
    final urls = <String>[
      'https://vadamap.ec.iau.ir/',
      'https://www.time.ir/',
      if (extraHttpUrl != null && extraHttpUrl.isNotEmpty) extraHttpUrl,
    ];
    for (final u in urls) {
      try {
        await client.request(
          'GET',
          u,
          followRedirects: true,
          timeout: const Duration(seconds: 6),
          retries: 0,
        );
        if (client.lastServerUtc != null) {
          final host = Uri.tryParse(u)?.host ?? u;
          update(client.lastServerUtc!, host, true);
          return;
        }
      } catch (_) {}
    }

    update(DateTime.now().toUtc(), 'ساعت سیستم', false);
  }

  Future<DateTime?> _querySntpUtc(String host) async {
    RawDatagramSocket? sock;
    try {
      final addrs = await InternetAddress.lookup(host).timeout(const Duration(seconds: 2));
      final ipv4 = addrs.where((a) => a.type == InternetAddressType.IPv4).toList();
      if (ipv4.isEmpty) return null;
      sock = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
      final pkt = Uint8List(48);
      pkt[0] = 0x1b;
      final t0 = DateTime.now().millisecondsSinceEpoch;
      final completer = Completer<DateTime?>();

      final sub = sock.listen((event) {
        if (event == RawSocketEvent.read && !completer.isCompleted) {
          final dg = sock?.receive();
          if (dg != null && dg.data.length >= 48) {
            final bd = ByteData.sublistView(dg.data);
            final sec = bd.getUint32(40);
            final frac = bd.getUint32(44);
            if (sec > 2208988800) {
              final rttSec = (DateTime.now().millisecondsSinceEpoch - t0) / 1000.0;
              final unixSec = (sec - 2208988800) + (frac / 4294967296.0) + (rttSec / 2.0);
              completer.complete(
                DateTime.fromMillisecondsSinceEpoch((unixSec * 1000).round(), isUtc: true),
              );
              return;
            }
          }
          completer.complete(null);
        }
      });

      sock.send(pkt, ipv4.first, 123);
      final res = await completer.future.timeout(
        const Duration(milliseconds: 2200),
        onTimeout: () => null,
      );
      await sub.cancel();
      return res;
    } catch (_) {
      return null;
    } finally {
      sock?.close();
    }
  }
}
