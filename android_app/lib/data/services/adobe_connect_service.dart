import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'dart:ui' as ui;

import '../../core/utils/persian_utils.dart';
import '../../domain/models/app_models.dart';
import '../../domain/services/auto_repeat_engine.dart';
import 'android_platform_service.dart';
import 'http_cookie_client.dart';
import 'whiteboard_renderer.dart';

const Map<int, String> chatTypeLabels = <int, String>{
  0: 'همگانی',
  1: 'ارائه‌دهندگان',
  2: 'خصوصی',
  4: 'وضعیت',
  5: 'میزبان‌ها',
};

const Set<int> _typingStatusCodes = <int>{6, 7};

({String host, String path, String session}) parseAdobeRoomUrl(
  String rawUrl, {
  String? overrideSession,
}) {
  var url = rawUrl.trim();
  if (url.isEmpty) {
    throw const FormatException('آدرس اتاق ادوبی کانکت خالی است.');
  }
  if (!url.startsWith('http://') && !url.startsWith('https://')) {
    url = 'https://$url';
  }
  final parsed = Uri.parse(url);
  final host = parsed.authority;
  var path = parsed.path.isEmpty ? '/' : parsed.path;
  if (!path.endsWith('/')) path = '$path/';
  final session = (overrideSession != null && overrideSession.trim().isNotEmpty)
      ? overrideSession.trim()
      : (parsed.queryParameters['session'] ?? '').trim();

  if (host.isEmpty) {
    throw const FormatException('آدرس اتاق نامعتبر است (نام دامنه وجود ندارد).');
  }
  if (session.isEmpty) {
    throw const FormatException(
      'پارامتر session= در آدرس اتاق یافت نشد. لینک کامل دارای ?session=... یا توکن Session را وارد کنید.',
    );
  }
  return (host: host, path: path, session: session);
}

List<({String proto, int port})> _parseProtoList(
  String raw,
  String defaultProto,
  int defaultPort,
) {
  final out = <({String proto, int port})>[];
  for (final entry in raw.split(',')) {
    final clean = entry.trim();
    if (clean.isEmpty) continue;
    final idx = clean.indexOf(':');
    if (idx > 0) {
      final p = clean.substring(0, idx).trim();
      final pt = int.tryParse(clean.substring(idx + 1).trim()) ?? defaultPort;
      out.add((proto: p, port: pt));
    } else {
      out.add((proto: clean, port: defaultPort));
    }
  }
  return out.isEmpty ? [(proto: defaultProto, port: defaultPort)] : out;
}

/// Safely resolve an Adobe Connect content URL (absolute, origin-root `_a...`, or relative)
/// and properly percent-encode spaces & Persian UTF-8 characters.
String resolveAcUrl(
  String baseUrl,
  String targetUrl, {
  Map<String, dynamic>? extraParams,
}) {
  var raw = targetUrl.trim();
  if (raw.isEmpty) return '';
  if (raw.startsWith('./')) raw = raw.substring(2);

  final baseUri = Uri.parse(baseUrl);
  final origin = baseUri.hasAuthority
      ? '${baseUri.scheme.isEmpty ? 'https' : baseUri.scheme}://${baseUri.authority}'
      : baseUrl;

  String resolved;
  if (raw.startsWith('//')) {
    final scheme = baseUri.scheme.isEmpty ? 'https' : baseUri.scheme;
    resolved = '$scheme:$raw';
  } else if (raw.startsWith('http://') || raw.startsWith('https://')) {
    resolved = raw;
  } else if (raw.startsWith('/')) {
    resolved = '$origin$raw';
  } else if (raw.startsWith('_a') ||
      raw.startsWith('system/') ||
      raw.startsWith('content/') ||
      raw.startsWith('common/') ||
      raw.startsWith('api/')) {
    resolved = '$origin/$raw';
  } else {
    final normBase = baseUrl.endsWith('/') ? baseUrl : '$baseUrl/';
    resolved = Uri.parse(normBase).resolve(Uri.encodeFull(raw)).toString();
  }

  // Safely percent-encode spaces and non-ASCII UTF-8 without double-encoding existing %XX
  resolved = encodeAcHttpUrl(resolved);

  if (extraParams != null && extraParams.isNotEmpty) {
    final parsed = Uri.parse(resolved);
    final existing = parsed.queryParameters;
    final addPairs = <String>[];
    extraParams.forEach((k, v) {
      final ks = k.trim();
      if (ks.isEmpty || v == null || existing.containsKey(ks)) return;
      addPairs.add('${Uri.encodeQueryComponent(ks)}=${Uri.encodeQueryComponent('$v')}');
    });
    if (addPairs.isNotEmpty) {
      final sep = parsed.hasQuery && parsed.query.isNotEmpty ? '&' : '?';
      resolved = '$resolved$sep${addPairs.join('&')}';
    }
  }
  return resolved;
}

/// Percent-encode raw spaces & Persian/non-ASCII UTF-8 bytes while preserving valid %XX escapes.
String encodeAcHttpUrl(String rawUrl) {
  final s = rawUrl.trim();
  if (s.isEmpty) return '';
  final sb = StringBuffer();
  final bytes = utf8.encode(s);
  for (var i = 0; i < bytes.length; i++) {
    final b = bytes[i];
    if (b == 0x25 && i + 2 < bytes.length && _isHexDigit(bytes[i + 1]) && _isHexDigit(bytes[i + 2])) {
      // Preserve existing %XX escape sequence
      sb.writeCharCode(b);
      sb.writeCharCode(bytes[i + 1]);
      sb.writeCharCode(bytes[i + 2]);
      i += 2;
    } else if (b == 0x20 || b < 0x21 || b > 0x7E) {
      sb.write('%${b.toRadixString(16).toUpperCase().padLeft(2, '0')}');
    } else {
      sb.writeCharCode(b);
    }
  }
  return sb.toString();
}

bool _isHexDigit(int b) =>
    (b >= 0x30 && b <= 0x39) || (b >= 0x41 && b <= 0x46) || (b >= 0x61 && b <= 0x66);

String _sanitizeUrlForLog(String url) {
  try {
    final u = Uri.parse(url);
    final segs = u.pathSegments;
    return segs.isNotEmpty ? segs.last : u.path;
  } catch (_) {
    return url.split('?').first;
  }
}

/// Extract `(slotName, changeCode, unpackedValue)` from an Adobe Connect SOSync `changeList` item.
({String? slot, String code, dynamic value}) extractSoItemValue(Map<String, dynamic> item) {
  final rawName = (item['name'] ?? '').toString().trim();
  final slot = rawName.isEmpty ? null : rawName;
  final code = (item['code'] ?? '').toString().trim().toLowerCase();
  if (code == 'delete' || code == 'clear') {
    return (slot: slot, code: code, value: null);
  }
  for (final key in const ['oldValue', 'newValue', 'value']) {
    if (!item.containsKey(key)) continue;
    final val = item[key];
    if (val == null) continue;
    if (val is Map && val.containsKey('arg_0')) {
      return (slot: slot, code: code, value: val['arg_0']);
    }
    return (slot: slot, code: code, value: val);
  }
  return (slot: slot, code: code, value: null);
}

/// Build ordered list of candidate HTTPS URLs for an Adobe Connect document/image,
/// matching the official HTML5 client `PDFModel.getPDFURL()` + fallback routes.
List<String> buildAcDocumentCandidateUrls({
  required String host,
  required String baseUrl,
  required String ticket,
  required Map<String, dynamic> doc,
  required bool isPdf,
}) {
  final candidates = <String>[];
  final paramsMap = doc['parameters'] is Map
      ? Map<String, dynamic>.from(doc['parameters'] as Map)
      : const <String, dynamic>{};
  final origin = 'https://$host';

  void add(String u, {bool addParams = true, bool preferOrigin = false}) {
    if (u.trim().isEmpty) return;
    final full = resolveAcUrl(
      preferOrigin ? '$origin/' : baseUrl,
      u,
      extraParams: addParams ? paramsMap : null,
    );
    if (full.isNotEmpty && !candidates.contains(full)) {
      candidates.add(full);
    }
  }

  final theUrl = (doc['theUrl'] ?? '').toString().trim();
  final dlUrl = (doc['downloadUrl'] ?? '').toString().trim();
  final outPath = (doc['contentOutputPath'] ?? '').toString().trim();
  final theName = (doc['theName'] ?? '').toString().trim();

  final pdfDirectUrls = <String>[];
  if (dlUrl.isNotEmpty) {
    final exactAc = dlUrl
        .replaceAll('/system/download?download-url=', '')
        .replaceAll('&name=', '');
    if (exactAc.isNotEmpty && exactAc != dlUrl) {
      pdfDirectUrls.add(exactAc);
    }
    if (dlUrl.contains('download-url=')) {
      try {
        final qs = Uri.parse(encodeAcHttpUrl(dlUrl)).queryParameters;
        final inner = (qs['download-url'] ?? '').trim();
        final fname = (qs['name'] ?? '').trim();
        if (inner.isNotEmpty) {
          if (fname.isNotEmpty) {
            final joined = inner.endsWith('/')
                ? '$inner$fname'
                : (inner.toLowerCase().endsWith(fname.toLowerCase()) ? inner : '$inner/$fname');
            if (!pdfDirectUrls.contains(joined)) pdfDirectUrls.add(joined);
          }
          if (!pdfDirectUrls.contains(inner)) pdfDirectUrls.add(inner);
        }
      } catch (_) {}
    }
  }

  final dlWithTicket = dlUrl.isNotEmpty
      ? (ticket.isNotEmpty && !dlUrl.contains('ticket=') ? '$dlUrl&ticket=$ticket' : dlUrl)
      : '';

  if (isPdf) {
    for (final u in pdfDirectUrls) {
      add(u, addParams: false, preferOrigin: true);
      if (ticket.isNotEmpty && !u.contains('ticket=')) {
        final sep = u.contains('?') ? '&' : '?';
        add('$u${sep}ticket=$ticket', addParams: false, preferOrigin: true);
      }
    }
    if (outPath.isNotEmpty) {
      final baseOut = outPath.endsWith('/') ? outPath : '$outPath/';
      add('${baseOut}connect.pdf?pdfhtmlclient=true', addParams: true, preferOrigin: true);
      if (ticket.isNotEmpty) {
        add(
          '${baseOut}connect.pdf?pdfhtmlclient=true&ticket=$ticket',
          addParams: true,
          preferOrigin: true,
        );
      }
      if (theName.isNotEmpty && isPdfFilename(theName)) {
        add('$baseOut$theName', addParams: false, preferOrigin: true);
      }
    }
    if (dlUrl.isNotEmpty) add(dlUrl, addParams: false, preferOrigin: true);
    if (dlWithTicket.isNotEmpty) add(dlWithTicket, addParams: false, preferOrigin: true);
    if (theUrl.isNotEmpty) add(theUrl, addParams: true);
  } else {
    if (theUrl.isNotEmpty) {
      add(theUrl, addParams: true);
      add(theUrl, addParams: true, preferOrigin: true);
    }
    for (final u in pdfDirectUrls) {
      add(u, addParams: false, preferOrigin: true);
    }
    if (dlUrl.isNotEmpty) add(dlUrl, addParams: false, preferOrigin: true);
    if (dlWithTicket.isNotEmpty) add(dlWithTicket, addParams: false, preferOrigin: true);
    if (outPath.isNotEmpty && theName.isNotEmpty) {
      final baseOut = outPath.endsWith('/') ? outPath : '$outPath/';
      add('$baseOut$theName', addParams: false, preferOrigin: true);
    }
  }
  return candidates;
}

typedef AdobeEventCallback = void Function(String eventType, Map<String, dynamic> payload);

class _ActiveAudioStream {
  _ActiveAudioStream({
    required this.nsId,
    required this.uid,
    required this.speakerKey,
    required this.userName,
    required this.streamId,
    required this.streamName,
    required this.playName,
  });

  final String nsId;
  final String uid;
  final String speakerKey;
  String userName;
  final String streamId;
  final String streamName;
  final String playName;
  bool created = false;
  bool loggedAudio = false;
}

class _ActiveScreenStream {
  _ActiveScreenStream({
    required this.nsId,
    required this.streamKey,
    required this.podId,
    required this.podName,
    required this.ctId,
    required this.streamId,
    required this.streamName,
    required this.title,
  });

  final String nsId;
  final String streamKey;
  final String podId;
  final String podName;
  final String ctId;
  final String streamId;
  final String streamName;
  final String title;
  bool created = false;
  bool snapshotEmitted = false;
  bool decodingBusy = false;
}

/// Full Dart port of Windows `AdobeConnectChatWatcher`:
///   - Live chat (public, private, presenters, hosts) + Auto-Repeat Bot + One-Time Greeting
///   - Share Pods (`FtContent`, `ContentDb_so`, `FtFileShare`): static images, PDF slides
///     (via native Android PdfRenderer), Whiteboard (`WB8`) & PDF annotation overlays (`wbCTID`),
///     and Live Screen Share (`streamList` + binary video NetStream)
///   - Live Multi-Speaker VoIP Voice (`voipUsers`, `streamList`, `unifiedVoice`, binary audio NetStream)
class AdobeConnectWatcher {
  AdobeConnectWatcher({
    required this.accountId,
    required this.host,
    required this.path,
    required this.session,
    required this.platform,
    required this.onEvent,
    this.historyCount = 200,
    this.autoReconnect = true,
    bool autoRepeat = true,
    int repeatCount = 3,
    double repeatWindow = 60.0,
    double repeatCooldown = 120.0,
    bool repeatDistinctUsers = true,
    this.greetingEnabled = false,
    String greetingText = '',
    bool greetingAlreadySent = false,
    this.greetingDelaySec = 1.8,
    this.receiveSharedMedia = true,
    this.receiveScreenShare = true,
    this.receiveVoice = true,
  })  : greetingText = greetingText.trim(),
        _greetingSent = greetingAlreadySent,
        sessionHash = makeSessionHash(host, path, session),
        _baseUrl = 'https://$host$path',
        repeatDetector = RepeatDetector(
          enabled: autoRepeat,
          threshold: repeatCount,
          windowSeconds: repeatWindow,
          cooldownSeconds: repeatCooldown,
          distinctUsers: repeatDistinctUsers,
        );

  final String accountId;
  final String host;
  final String path;
  final String session;
  final AndroidPlatformService platform;
  final int historyCount;
  final bool autoReconnect;
  final AdobeEventCallback onEvent;
  final RepeatDetector repeatDetector;
  final String sessionHash;
  final double greetingDelaySec;

  bool greetingEnabled;
  String greetingText;
  bool _greetingSent;
  ({String podId, DateTime sendAt})? _pendingGreeting;

  bool receiveSharedMedia;
  bool receiveScreenShare;
  bool receiveVoice;
  Map<String, String> launchParams = <String, String>{};
  String _baseUrl;

  String? myUserId;
  String myRoomUserId = '';
  String myUserName = '';
  String myRole = 'viewer';
  Map<String, dynamic> myEnhancedRights = <String, dynamic>{};
  int myUserStatus = 0;
  bool handRaised = false;
  bool voipEnabledForParticipants = false;
  bool hasMicRights = false;
  bool myMicConnecting = false;
  bool myMicConnected = false;
  bool myMicPublishing = false;
  bool myMicMuted = false;
  String _myVoipStreamId = '';
  Map<String, dynamic> _myVoipUserObj = <String, dynamic>{};
  String _myPubNsId = '';
  String _myPubStreamName = '';
  bool _myPubReady = false;
  DateTime? _lastVadEmitAt;
  bool _lastVadSpeaking = false;
  String roomTitle = '';
  final Set<String> _seenKeys = <String>{};
  final Map<String, String> chatPods = <String, String>{};
  String? _activeChatPodId;
  bool _loggedIn = false;
  int _greetingRetries = 0;
  final Map<String, String> _historyResponders = <String, String>{};
  final Set<String> _onlineUsers = <String>{};
  final Map<String, String> _userNames = <String, String>{};
  int _nextResponderId = 1;
  int _nextNsNum = 1;
  int _sessionGen = 0;
  bool _stopped = false;
  WebSocket? _activeWs;
  Timer? _heartbeatTimer;

  // Live VoIP voice state
  final Map<String, Map<String, dynamic>> voipUsers = <String, Map<String, dynamic>>{};
  final Map<String, _ActiveAudioStream> _activeAudioStreams = <String, _ActiveAudioStream>{};
  final Map<String, String> _streamAudioNs = <String, String>{};
  final Map<String, String> _uidAudioNs = <String, String>{};

  // Share Pod / PDF / Whiteboard / Screen Share state
  final Map<String, String> sharePods = <String, String>{};
  final Map<String, String> fileSharePods = <String, String>{};
  final Map<String, Map<String, dynamic>> contentDb = <String, Map<String, dynamic>>{};
  final Map<String, Map<String, dynamic>> streamList = <String, Map<String, dynamic>>{};
  final Map<String, Map<String, String>> sharePodState = <String, Map<String, String>>{};
  final Set<String> _subscribedPdfSos = <String>{};
  final Set<String> _subscribedWbSos = <String>{};
  final Map<String, ({String docId, String title, int pageCount})> _pdfDocs =
      <String, ({String docId, String title, int pageCount})>{};
  final Map<String, int> _pdfPages = <String, int>{};
  final Map<String, String> _pdfPodMap = <String, String>{};
  final Map<String, Uint8List> _podBaseImage = <String, Uint8List>{};
  final Map<String, SharedClassItem> _podLatestItem = <String, SharedClassItem>{};
  final Map<String, String> _podOverlayWb = <String, String>{};
  final Map<String, WhiteboardCanvasRenderer> _wbRenderers = <String, WhiteboardCanvasRenderer>{};
  final Map<String, String> _wbPages = <String, String>{};
  final Map<String, ({String podId, bool overlay, String title})> _wbMeta =
      <String, ({String podId, bool overlay, String title})>{};
  final Map<String, Timer> _wbDebounceTimers = <String, Timer>{};
  final Map<String, _ActiveScreenStream> _activeScreenStreams = <String, _ActiveScreenStream>{};
  final Map<String, String> _podScreenNs = <String, String>{};
  final Set<String> _seenFileShareKeys = <String>{};
  final Set<String> _fetchedShareSigs = <String>{};
  final Set<String> _missingCtLogged = <String>{};

  bool get isStopped => _stopped;

  void configureAutoRepeat({
    required bool enabled,
    required int threshold,
    required double windowSeconds,
    required double cooldownSeconds,
    required bool distinctUsers,
  }) {
    repeatDetector.configure(
      enabled: enabled,
      threshold: threshold,
      windowSeconds: windowSeconds,
      cooldownSeconds: cooldownSeconds,
      distinctUsers: distinctUsers,
    );
  }

  String? _pickTargetChatPod([String? explicitPodId]) {
    if (explicitPodId != null && explicitPodId.isNotEmpty && chatPods.containsKey(explicitPodId)) {
      return explicitPodId;
    }
    if (_activeChatPodId != null && chatPods.containsKey(_activeChatPodId)) {
      return _activeChatPodId;
    }
    if (chatPods.isNotEmpty) return chatPods.keys.first;
    return null;
  }

  void configureGreeting(bool enabled, String text) {
    greetingEnabled = enabled;
    greetingText = text.trim();
    if (!greetingEnabled || greetingText.isEmpty) {
      _pendingGreeting = null;
      return;
    }
    if (_loggedIn && !_greetingSent && _pendingGreeting == null) {
      final podId = _pickTargetChatPod();
      if (podId != null) {
        _greetingRetries = 0;
        _pendingGreeting = (
          podId: podId,
          sendAt: DateTime.now().add(const Duration(milliseconds: 500)),
        );
      }
    }
  }

  void resetGreetingSent() {
    _greetingSent = false;
    _greetingRetries = 0;
    if (_loggedIn && greetingEnabled && greetingText.isNotEmpty) {
      final podId = _pickTargetChatPod();
      if (podId != null) {
        _pendingGreeting = (
          podId: podId,
          sendAt: DateTime.now().add(const Duration(milliseconds: 500)),
        );
      }
    }
  }

  void setReceiveScreenShare(bool enabled) {
    receiveScreenShare = enabled;
    final ws = _activeWs;
    if (ws == null || ws.readyState != WebSocket.open) return;
    if (!enabled) {
      for (final pid in _podScreenNs.keys.toList()) {
        _stopScreenStreamForPod(ws, pid);
      }
    } else {
      for (final pid in sharePodState.keys.toList()) {
        _syncSharePodContent(ws, pid);
      }
      _syncFallbackScreenStreams(ws);
    }
  }

  void setReceiveVoice(bool enabled) {
    receiveVoice = enabled;
    final ws = _activeWs;
    if (ws == null || ws.readyState != WebSocket.open) return;
    if (!enabled) {
      for (final sid in _streamAudioNs.keys.toList()) {
        _stopAudioStream(ws, sid);
      }
      unawaited(platform.clearClassVoiceAccount(accountId));
      _emitVoipRoster();
    } else {
      _syncAllVoiceStreams(ws);
    }
  }

  Future<bool> requestPdfPage(String ctId, int page1Based) async {
    final cid = normalizeAcId(ctId);
    final doc = _pdfDocs[cid];
    if (doc == null || doc.pageCount <= 0) return false;
    final podId = _pdfPodMap[cid] ?? '';
    final clamped = page1Based.clamp(1, doc.pageCount);
    _pdfPages[cid] = clamped;
    await _renderAndEmitPdfPage(_sessionGen, podId, cid, clamped, fromInstructor: false);
    return true;
  }

  bool refreshSharedContent() {
    final ws = _activeWs;
    if (ws == null || ws.readyState != WebSocket.open || _stopped || !receiveSharedMedia) {
      return false;
    }
    _fetchedShareSigs.clear();
    _missingCtLogged.clear();
    var syncedAny = false;
    for (final entry in sharePodState.entries.toList()) {
      entry.value['last_sig'] = '';
      final cid = normalizeAcId(entry.value['ctID']);
      if (cid.isNotEmpty && cid != '0') {
        syncedAny = true;
        _syncSharePodContent(ws, entry.key);
      }
    }
    if (receiveScreenShare && _syncFallbackScreenStreams(ws)) {
      syncedAny = true;
    }
    if (!syncedAny) {
      _emit('log', {
        'level': 'info',
        'text':
            'بررسی مجدد اشتراک‌گذاری: ${toPersianDigits(sharePods.length)} پاد Share و '
            '${toPersianDigits(contentDb.length)} محتوا ثبت شده، محتوای فعالی در حال نمایش نیست.',
      });
    }
    return syncedAny;
  }

  bool sendManualMessage(String text, {String? podId}) {
    final target = _pickTargetChatPod(podId);
    if (target == null) return false;
    return sendChatMessage(target, text);
  }

  bool sendChatMessage(String podId, String text) {
    final clean = text.trim();
    if (clean.isEmpty) return false;
    final clipped = clean.length > 1024 ? clean.substring(0, 1024) : clean;
    final ws = _activeWs;
    if (ws == null || ws.readyState != WebSocket.open) return false;
    try {
      ws.add(jsonEncode({
        'type': 'NCFunc',
        'method': 'call',
        'method-name': 'clientToServerCall',
        'params': [
          podId,
          'sendMessage',
          [0, clipped, -1, 'Default', -1],
        ],
      }));
      return true;
    } catch (e) {
      _emit('log', {'level': 'error', 'text': 'خطا در ارسال پیام: $e'});
      return false;
    }
  }

  Future<void> stop() async {
    _stopped = true;
    _heartbeatTimer?.cancel();
    _heartbeatTimer = null;
    await _resetMediaAndVoiceState();
    final ws = _activeWs;
    _activeWs = null;
    if (ws != null) {
      try {
        await ws.close();
      } catch (_) {}
    }
  }

  void _emit(String event, Map<String, dynamic> payload) {
    try {
      onEvent(event, payload);
    } catch (_) {}
  }

  void _wsSend(WebSocket ws, Map<String, dynamic> obj) {
    if (ws.readyState != WebSocket.open) return;
    try {
      ws.add(jsonEncode(obj));
    } catch (_) {}
  }

  dynamic _roomUidArg() {
    final u = normalizeAcId(myRoomUserId);
    final parsed = int.tryParse(u);
    return parsed ?? u;
  }

  bool _isSelfUid(String uid) {
    final u = normalizeAcId(uid);
    if (u.isEmpty) return false;
    if (myRoomUserId.isNotEmpty && u == normalizeAcId(myRoomUserId)) return true;
    if (myUserId != null && myUserId!.isNotEmpty && u == normalizeAcId(myUserId)) return true;
    return false;
  }

  ClassMicState getMicState() => ClassMicState(
        roomUserId: myRoomUserId,
        role: myRole,
        handRaised: handRaised,
        voipForParticipants: voipEnabledForParticipants,
        hasMicRights: hasMicRights,
        micConnecting: myMicConnecting,
        micConnected: myMicConnected,
        micPublishing: myMicPublishing,
        micMuted: myMicMuted,
      );

  void _emitMicState({bool rightsJustGranted = false, bool rightsJustRevoked = false}) {
    _emit('mic_state', {
      'mic_state': getMicState(),
      'rights_just_granted': rightsJustGranted,
      'rights_just_revoked': rightsJustRevoked,
    });
  }

  void _recomputeMicRights(WebSocket? ws, {bool announce = true}) {
    final prev = hasMicRights;
    final roleOk = myRole == 'owner' || myRole == 'presenter';
    final enhancedOk = myEnhancedRights['FtVoice'] == true;
    hasMicRights = roleOk || voipEnabledForParticipants || enhancedOk;
    if (hasMicRights != prev) {
      if (hasMicRights && announce) {
        _emit('log', {'level': 'info', 'text': '🎙 میزبان دسترسی میکروفون را برای شما فعال کرد!'});
        _emitMicState(rightsJustGranted: true);
      } else if (!hasMicRights) {
        if (myMicConnected || myMicConnecting) {
          _stopMyPublishStream(ws);
          myMicConnecting = false;
          myMicConnected = false;
          myMicPublishing = false;
        }
        if (announce) {
          _emit('log', {'level': 'warn', 'text': '🔇 دسترسی میکروفون شما توسط میزبان بسته شد.'});
        }
        _emitMicState(rightsJustRevoked: true);
      }
    } else {
      _emitMicState();
    }
  }

  bool setHandRaised(bool raised) {
    final ws = _activeWs;
    if (ws == null || ws.readyState != WebSocket.open || !_loggedIn || myRoomUserId.isEmpty) {
      return false;
    }
    final uidArg = _roomUidArg();
    final fullName = myUserName.isNotEmpty
        ? myUserName
        : (_userNames[myRoomUserId] ?? 'دانشجو');
    final newStatus =
        raised ? ((myUserStatus ~/ 10) * 10 + 1) : ((myUserStatus ~/ 10) * 10);
    if (myRole == 'viewer') {
      _wsSend(ws, {
        'type': 'NCFunc',
        'method': 'call',
        'method-name': 'userMgrCall',
        'params': [
          'raiseHandQueueRequest',
          [uidArg, raised, fullName],
        ],
      });
    }
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'call',
      'method-name': 'userMgrCall',
      'params': [
        'createRaiseHandToast',
        [uidArg, myRole, raised],
      ],
    });
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'call',
      'method-name': 'userMgrCall',
      'params': [
        'setUserStatusAt',
        [uidArg, newStatus],
      ],
    });
    myUserStatus = newStatus;
    handRaised = raised;
    _emit('log', {
      'level': 'info',
      'text': raised ? '✋ درخواست اجازه صحبت (دست بالا) برای میزبان ارسال شد.' : 'دست شما پایین آورده شد.',
    });
    _emitMicState();
    return true;
  }

  String? connectMyMic() {
    final ws = _activeWs;
    if (ws == null || ws.readyState != WebSocket.open || !_loggedIn || myRoomUserId.isEmpty) {
      return 'ابتدا باید به کلاس متصل باشید.';
    }
    if (!hasMicRights) {
      return 'هنوز دسترسی میکروفون ندارید. ابتدا روی «اجازه صحبت» بزنید تا میزبان مجوز دهد.';
    }
    if (myMicConnected || myMicConnecting) return null;
    final uidArg = _roomUidArg();
    final fullName = myUserName.isNotEmpty
        ? myUserName
        : (_userNames[myRoomUserId] ?? 'دانشجو');
    myMicConnecting = true;
    myMicMuted = false;
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'call',
      'method-name': 'voipCall',
      'params': [
        'addVoipUser',
        [
          uidArg,
          {
            'userName': fullName,
            'isMuted': false,
            'isSpeaking': false,
            'activityLevel': 0,
          },
          true,
        ],
      ],
    });
    _emit('log', {'level': 'info', 'text': '🎤 در حال اتصال میکروفون به اتاق کلاس...'});
    _emitMicState();
    return null;
  }

  bool setMyMicMuted(bool muted) {
    final ws = _activeWs;
    if (ws == null || ws.readyState != WebSocket.open || !_loggedIn || myRoomUserId.isEmpty) {
      return false;
    }
    if (!myMicConnected && !myMicConnecting) return false;
    myMicMuted = muted;
    final obj = Map<String, dynamic>.from(_myVoipUserObj);
    obj.putIfAbsent('userName', () => myUserName.isNotEmpty ? myUserName : 'دانشجو');
    obj['isMuted'] = muted;
    if (muted) {
      obj['isSpeaking'] = false;
      obj['activityLevel'] = 0;
    }
    _myVoipUserObj = obj;
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'call',
      'method-name': 'voipCall',
      'params': [
        'updateVoipUser',
        [_roomUidArg(), obj],
      ],
    });
    _emit('log', {
      'level': 'info',
      'text': muted ? '🔇 میکروفون شما بی‌صدا شد.' : '🎙 میکروفون شما وصل شد (در حال صحبت).',
    });
    _emitMicState();
    return true;
  }

  bool disconnectMyMic() {
    final ws = _activeWs;
    _stopMyPublishStream(ws);
    final wasActive = myMicConnected || myMicConnecting;
    myMicConnecting = false;
    myMicConnected = false;
    myMicPublishing = false;
    myMicMuted = false;
    _myVoipStreamId = '';
    _myVoipUserObj = <String, dynamic>{};
    if (ws != null && ws.readyState == WebSocket.open && _loggedIn && myRoomUserId.isNotEmpty && wasActive) {
      _wsSend(ws, {
        'type': 'NCFunc',
        'method': 'call',
        'method-name': 'voipCall',
        'params': [
          'removeVoipUser',
          [_roomUidArg()],
        ],
      });
    }
    if (wasActive) {
      _emit('log', {'level': 'info', 'text': '🎤 اتصال میکروفون قطع شد.'});
    }
    _emitMicState();
    return true;
  }

  void _stopMyPublishStream(WebSocket? ws) {
    final nsId = _myPubNsId;
    _myPubNsId = '';
    _myPubStreamName = '';
    _myPubReady = false;
    myMicPublishing = false;
    if (nsId.isNotEmpty && ws != null && ws.readyState == WebSocket.open) {
      _wsSend(ws, {'type': 'NSFunc', 'method': 'stop', 'nsId': nsId});
      _wsSend(ws, {'type': 'NCFunc', 'method': 'destroyNetStream', 'nsId': nsId});
    }
  }

  void _maybeStartMyPublishStream(WebSocket ws) {
    final sid = normalizeAcId(_myVoipStreamId);
    if (sid.isEmpty) return;
    final sdesc = streamList[sid];
    if (sdesc == null) return;
    final streamName = (sdesc['streamName'] ?? '').toString().trim();
    if (streamName.isEmpty) return;
    if (_myPubNsId.isNotEmpty && _myPubStreamName == streamName) return;
    _stopMyPublishStream(ws);
    final nsId = 'nsID_${_nextNsNum++}';
    _myPubNsId = nsId;
    _myPubStreamName = streamName;
    _myPubReady = false;
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'createNetStream',
      'nsId': nsId,
      'mediaAvailable': true,
      'streamName': streamName,
    });
  }

  bool sendMicAudioFlvPayload(Uint8List flvPayload, {double rms = 0.0}) {
    final ws = _activeWs;
    final nsId = _myPubNsId;
    if (ws == null ||
        ws.readyState != WebSocket.open ||
        !_myPubReady ||
        nsId.isEmpty ||
        myMicMuted ||
        flvPayload.isEmpty) {
      return false;
    }
    final nsBytes = utf8.encode(nsId);
    final pkt = Uint8List(9 + nsBytes.length + flvPayload.length);
    final bd = ByteData.sublistView(pkt);
    pkt[0] = nsPktAudio;
    bd.setUint32(1, DateTime.now().millisecondsSinceEpoch & 0xFFFFFFFF, Endian.big);
    bd.setUint32(5, nsBytes.length, Endian.big);
    pkt.setRange(9, 9 + nsBytes.length, nsBytes);
    pkt.setRange(9 + nsBytes.length, pkt.length, flvPayload);
    try {
      ws.add(pkt);
    } catch (_) {
      return false;
    }

    final now = DateTime.now();
    final speaking = rms >= 0.04;
    final elapsedMs = _lastVadEmitAt == null ? 9999 : now.difference(_lastVadEmitAt!).inMilliseconds;
    if ((speaking != _lastVadSpeaking && elapsedMs >= 350) || (speaking && elapsedMs >= 1200)) {
      _lastVadEmitAt = now;
      _lastVadSpeaking = speaking;
      final obj = Map<String, dynamic>.from(_myVoipUserObj);
      obj.putIfAbsent('userName', () => myUserName.isNotEmpty ? myUserName : 'دانشجو');
      obj['isMuted'] = false;
      obj['isSpeaking'] = speaking;
      obj['activityLevel'] = (rms * 100).round().clamp(0, 100);
      _myVoipUserObj = obj;
      _wsSend(ws, {
        'type': 'NCFunc',
        'method': 'call',
        'method-name': 'voipCall',
        'params': [
          'updateVoipUser',
          [_roomUidArg(), obj],
        ],
      });
    }
    return true;
  }

  // ---------------------------------------------------------------------------
  // Live VoIP Audio Stream Management
  // ---------------------------------------------------------------------------

  void _emitVoipRoster() {
    final roster = <VoiceSpeakerInfo>[];
    final seenKeys = <String>{};
    for (final entry in voipUsers.entries) {
      final uid = entry.key;
      final info = entry.value;
      if (_isSelfUid(uid)) continue;
      final sid = normalizeAcId(info['streamId']);
      final name = (info['userName'] ?? _userNames[uid] ?? 'سخنران $uid').toString().trim();
      final key = 'uid_$uid';
      seenKeys.add(key);
      final nsId = _uidAudioNs[uid] ?? (sid.isNotEmpty ? _streamAudioNs[sid] : null);
      final st = nsId != null ? _activeAudioStreams[nsId] : null;
      roster.add(VoiceSpeakerInfo(
        key: key,
        uid: uid,
        name: name.isEmpty ? 'سخنران' : name,
        streamId: sid,
        isSpeaking: st?.loggedAudio == true,
      ));
    }
    for (final st in _activeAudioStreams.values) {
      if (seenKeys.contains(st.speakerKey)) continue;
      seenKeys.add(st.speakerKey);
      roster.add(VoiceSpeakerInfo(
        key: st.speakerKey,
        uid: st.uid,
        name: st.userName,
        streamId: st.streamId,
        isSpeaking: st.loggedAudio,
      ));
    }
    _emit('voice_speakers', {'speakers': roster});
  }

  void _stopAudioStream(WebSocket? ws, String streamId) {
    final sid = normalizeAcId(streamId);
    final nsId = _streamAudioNs.remove(sid);
    if (nsId == null) return;
    final st = _activeAudioStreams.remove(nsId);
    if (st != null) {
      if (st.uid.isNotEmpty && _uidAudioNs[st.uid] == nsId) {
        _uidAudioNs.remove(st.uid);
      }
      unawaited(platform.removeClassVoiceSpeaker(accountId, st.speakerKey));
    }
    if (ws != null) {
      _wsSend(ws, {'type': 'NSFunc', 'method': 'stop', 'nsId': nsId});
      _wsSend(ws, {'type': 'NCFunc', 'method': 'destroyNetStream', 'nsId': nsId});
    }
  }

  void _stopAudioStreamForUid(WebSocket? ws, String uid) {
    final nsId = _uidAudioNs.remove(normalizeAcId(uid));
    if (nsId == null) return;
    final st = _activeAudioStreams[nsId];
    if (st != null) {
      _stopAudioStream(ws, st.streamId);
    }
  }

  void _ensureAudioStream(
    WebSocket ws,
    String streamId, {
    String uid = '',
    String userName = '',
  }) {
    if (!receiveVoice) return;
    final sid = normalizeAcId(streamId);
    if (sid.isEmpty) return;
    final sdesc = streamList[sid];
    if (sdesc == null) return;
    final streamName = (sdesc['streamName'] ?? '').toString().trim();
    if (streamName.isEmpty) return;
    final streamType = (sdesc['streamType'] ?? '').toString().trim();
    final pubUid = normalizeAcId(uid).isNotEmpty
        ? normalizeAcId(uid)
        : normalizeAcId(sdesc['streamPublisherID']);
    if (pubUid.isNotEmpty && _isSelfUid(pubUid)) {
      return;
    }
    if (streamName.toLowerCase().contains('screenshare') ||
        streamType.toLowerCase() == 'screenshare') {
      return;
    }

    var displayName = userName.trim();
    if (displayName.isEmpty && pubUid.isNotEmpty) {
      displayName = (voipUsers[pubUid]?['userName'] ?? _userNames[pubUid] ?? '').toString().trim();
    }
    if (displayName.isEmpty) {
      displayName = streamType == 'TelephonyAudio'
          ? 'صدای اتاق'
          : 'سخنران ${pubUid.isNotEmpty ? pubUid : sid}';
    }

    final existingNs = _streamAudioNs[sid];
    if (existingNs != null && _activeAudioStreams.containsKey(existingNs)) {
      final cur = _activeAudioStreams[existingNs]!;
      if (cur.streamName == streamName) {
        if (displayName.isNotEmpty) cur.userName = displayName;
        return;
      }
      _stopAudioStream(ws, sid);
    }

    final isTelephony = streamType == 'TelephonyAudio';
    final playName =
        (isTelephony && !streamName.startsWith('mp3:')) ? 'mp3:$streamName' : streamName;
    final nsId = 'nsID_${_nextNsNum++}';
    final speakerKey = pubUid.isNotEmpty ? 'uid_$pubUid' : 'sid_$sid';
    _streamAudioNs[sid] = nsId;
    if (pubUid.isNotEmpty) _uidAudioNs[pubUid] = nsId;
    _activeAudioStreams[nsId] = _ActiveAudioStream(
      nsId: nsId,
      uid: pubUid,
      speakerKey: speakerKey,
      userName: displayName,
      streamId: sid,
      streamName: streamName,
      playName: playName,
    );
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'createNetStream',
      'nsId': nsId,
      'mediaAvailable': true,
      'streamName': streamName,
    });
  }

  void _syncAllVoiceStreams(WebSocket ws) {
    if (!receiveVoice) return;
    for (final entry in voipUsers.entries.toList()) {
      final uid = entry.key;
      final sid = normalizeAcId(entry.value['streamId']);
      final uname = (entry.value['userName'] ?? _userNames[uid] ?? '').toString().trim();
      if (sid.isNotEmpty) {
        _ensureAudioStream(ws, sid, uid: uid, userName: uname);
      }
    }
    for (final entry in streamList.entries.toList()) {
      final sid = entry.key;
      final sdesc = entry.value;
      final stype = (sdesc['streamType'] ?? '').toString().trim();
      final sname = (sdesc['streamName'] ?? '').toString().trim().toLowerCase();
      if (sname.contains('screenshare') || stype.toLowerCase() == 'screenshare') continue;
      if (stype == 'TelephonyAudio' ||
          stype == 'cameraVoip' ||
          stype == 'voip' ||
          stype == 'audio' ||
          sname.startsWith('cameravoip') ||
          sname.startsWith('voip') ||
          sname.startsWith('audio')) {
        _ensureAudioStream(ws, sid, uid: normalizeAcId(sdesc['streamPublisherID']));
      }
    }
    _emitVoipRoster();
  }

  // ---------------------------------------------------------------------------
  // Share Pod, PDF Slides, Whiteboard Overlay & Live Screen Share
  // ---------------------------------------------------------------------------

  bool _hasAnyActiveSharePod() {
    for (final pstate in sharePodState.values) {
      final cid = normalizeAcId(pstate['ctID']);
      if (cid.isEmpty) continue;
      final n = double.tryParse(cid);
      if (n == null || n > 0) return true;
    }
    return _activeScreenStreams.isNotEmpty;
  }

  void _subscribeSharePod(WebSocket ws, String podId, String podName) {
    if (sharePods.containsKey(podId)) return;
    sharePods[podId] = podName;
    sharePodState[podId] = <String, String>{'ctID': '', 'sharerID': '', 'last_sig': ''};
    _emit('share_pod_found', {'pod_id': podId, 'pod_name': podName, 'pod_type': 'FtContent'});
    _emit('log', {'level': 'info', 'text': 'پاد اشتراک‌گذاری پیدا شد: $podName (id=$podId)'});
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'createAndConnectSharedObject',
      'soName': 'presenters/all/${podId}_Content',
      'persistence': true,
    });
  }

  void _subscribeFileSharePod(WebSocket ws, String podId, String podName) {
    if (fileSharePods.containsKey(podId)) return;
    fileSharePods[podId] = podName;
    _emit('share_pod_found', {'pod_id': podId, 'pod_name': podName, 'pod_type': 'FtFileShare'});
    _emit('log', {'level': 'info', 'text': 'پاد فایل‌های اشتراکی پیدا شد: $podName (id=$podId)'});
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'createAndConnectSharedObject',
      'soName': 'presenters/all/FtFileShare_FileInfo_$podId',
      'persistence': true,
    });
  }

  void _stopScreenStreamForPod(WebSocket? ws, String podId) {
    final nsId = _podScreenNs.remove(podId);
    if (nsId == null) return;
    final st = _activeScreenStreams.remove(nsId);
    if (st != null) {
      unawaited(platform.closeClassVideoStream(st.streamKey));
    }
    if (ws != null) {
      _wsSend(ws, {'type': 'NSFunc', 'method': 'stop', 'nsId': nsId});
      _wsSend(ws, {'type': 'NCFunc', 'method': 'destroyNetStream', 'nsId': nsId});
    }
  }

  void _startScreenStream(
    WebSocket ws,
    String podId,
    String ctId,
    String streamId,
    String title,
  ) {
    if (!receiveScreenShare || !receiveSharedMedia) return;
    final sid = normalizeAcId(streamId);
    final sdesc = streamList[sid];
    if (sdesc == null) return;
    final streamName = (sdesc['streamName'] ?? '').toString().trim();
    if (streamName.isEmpty) return;

    final existingNs = _podScreenNs[podId];
    if (existingNs != null && _activeScreenStreams.containsKey(existingNs)) {
      final cur = _activeScreenStreams[existingNs]!;
      if (cur.streamName == streamName && cur.ctId == ctId) return;
      _stopScreenStreamForPod(ws, podId);
    }

    final nsId = 'nsID_${_nextNsNum++}';
    final podName = sharePods[podId] ??
        (podId.startsWith('screen_auto_') ? 'اشتراک صفحه' : 'Share $podId');
    final streamKey = '${accountId}_${podId}_$nsId';
    _podScreenNs[podId] = nsId;
    _activeScreenStreams[nsId] = _ActiveScreenStream(
      nsId: nsId,
      streamKey: streamKey,
      podId: podId,
      podName: podName,
      ctId: ctId,
      streamId: sid,
      streamName: streamName,
      title: title.isNotEmpty ? title : 'اشتراک صفحه نمایش استاد',
    );
    _emit('shared_state', {
      'status': SharedMediaStatus(
        podId: podId,
        podName: podName,
        ctId: ctId,
        kind: 'screen',
        status: 'loading',
        title: title.isNotEmpty ? title : 'اشتراک صفحه نمایش استاد',
        text: 'در حال دریافت تصویر زنده صفحه نمایش استاد...',
      ),
    });
    _emit('log', {'level': 'info', 'text': 'دریافت اشتراک صفحه نمایش ($streamName) آغاز شد...'});
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'createNetStream',
      'nsId': nsId,
      'mediaAvailable': true,
      'streamName': streamName,
    });
  }

  bool _syncFallbackScreenStreams(WebSocket ws) {
    if (!receiveSharedMedia || !receiveScreenShare) return false;
    final subscribedIds = _activeScreenStreams.values.map((s) => s.streamId).toSet();
    var started = false;
    for (final entry in streamList.entries.toList()) {
      final sid = entry.key;
      if (subscribedIds.contains(sid)) continue;
      final sdesc = entry.value;
      final stype = (sdesc['streamType'] ?? '').toString().trim().toLowerCase();
      final sname = (sdesc['streamName'] ?? '').toString().trim();
      if (stype != 'screenshare' && !sname.toLowerCase().contains('screenshare')) continue;
      final pubUid = normalizeAcId(sdesc['streamPublisherID']);
      if (myUserId != null && myUserId!.isNotEmpty && pubUid == normalizeAcId(myUserId)) continue;
      final pubName = _userNames[pubUid] ?? '';
      final title = pubName.isNotEmpty ? 'اشتراک صفحه نمایش $pubName' : 'اشتراک صفحه نمایش استاد';
      _startScreenStream(ws, 'screen_auto_$sid', 'auto_$sid', sid, title);
      started = true;
    }
    return started;
  }

  void _handleNsSync(WebSocket ws, Map<String, dynamic> obj) {
    if (obj['method'] != 'onStatus') return;
    final nsId = (obj['nsId'] ?? '').toString();
    final stMap = obj['status'] is Map ? Map<String, dynamic>.from(obj['status']) : const {};
    if (stMap['code'] != 'Success' || stMap['description'] != 'StreamCreated') return;

    // 0. Outbound VoIP Microphone Publish Stream
    if (_myPubNsId.isNotEmpty && nsId == _myPubNsId && !_myPubReady) {
      _myPubReady = true;
      myMicConnecting = false;
      myMicConnected = true;
      myMicPublishing = true;
      _wsSend(ws, {
        'type': 'NSFunc',
        'method': 'publish',
        'nsId': nsId,
        'streamName': _myPubStreamName,
      });
      _emit('log', {'level': 'info', 'text': '🎙 میکروفون متصل شد — آماده صحبت هستید!'});
      _emitMicState();
      return;
    }

    // 1. Live Screen Share NetStream (video-only)
    final sst = _activeScreenStreams[nsId];
    if (sst != null && !sst.created) {
      sst.created = true;
      _wsSend(ws, {'type': 'NSFunc', 'method': 'receiveVideo', 'nsId': nsId, 'action': true});
      _wsSend(ws, {'type': 'NSFunc', 'method': 'receiveAudio', 'nsId': nsId, 'action': false});
      _wsSend(ws, {
        'type': 'NSFunc',
        'method': 'play',
        'nsId': nsId,
        'streamName': sst.streamName,
        'start': -1,
        'length': -1,
        'reset': 1,
        'mediaAvailable': true,
      });
      return;
    }

    // 2. Live VoIP Audio NetStream (audio-only)
    final ast = _activeAudioStreams[nsId];
    if (ast != null && !ast.created) {
      ast.created = true;
      _wsSend(ws, {'type': 'NSFunc', 'method': 'receiveAudio', 'nsId': nsId, 'action': true});
      _wsSend(ws, {'type': 'NSFunc', 'method': 'receiveVideo', 'nsId': nsId, 'action': false});
      _wsSend(ws, {
        'type': 'NSFunc',
        'method': 'play',
        'nsId': nsId,
        'streamName': ast.playName,
        'start': -1,
        'length': -1,
        'reset': 1,
        'mediaAvailable': true,
      });
    }
  }

  void _handleWsBinary(Uint8List raw) {
    if (_activeScreenStreams.isEmpty && _activeAudioStreams.isEmpty) return;
    final parsed = parseWsBinaryNsPacket(raw);
    if (parsed == null) return;

    // Live VoIP Audio packet (pktType == 3)
    if (parsed.pktType == nsPktAudio) {
      if (!receiveVoice) return;
      final ast = _activeAudioStreams[parsed.nsId];
      if (ast == null) return;
      final copyPayload = Uint8List.fromList(parsed.payload);
      unawaited(platform
          .feedClassAudioPacket(
        accountId: accountId,
        speakerKey: ast.speakerKey,
        speakerName: ast.userName,
        payload: copyPayload,
      )
          .then((codec) {
        if (codec.isNotEmpty && !ast.loggedAudio && !_stopped) {
          ast.loggedAudio = true;
          _emit('log', {
            'level': 'info',
            'text': '🎙 دریافت صدای «${ast.userName}» ($codec)',
          });
          _emitVoipRoster();
        }
      }));
      return;
    }

    // Live Screen Share Video packet (pktType == 4)
    if (parsed.pktType == nsPktVideo && receiveSharedMedia && receiveScreenShare) {
      final sst = _activeScreenStreams[parsed.nsId];
      if (sst == null || sst.decodingBusy) return;
      sst.decodingBusy = true;
      final copyPayload = Uint8List.fromList(parsed.payload);
      final gen = _sessionGen;
      unawaited(platform
          .feedClassVideoPacket(
        streamKey: sst.streamKey,
        payload: copyPayload,
        maxWidth: 1440,
      )
          .then((res) {
        sst.decodingBusy = false;
        if (!res.ok || res.jpegBytes.isEmpty || _stopped || gen != _sessionGen) return;
        final nowStr = formatTimeHms(toIranTime(DateTime.now()));
        _podBaseImage[sst.podId] = res.jpegBytes;
        final item = SharedClassItem(
          id: 'screen_${sst.podId}_${sst.ctId}',
          podId: sst.podId,
          podName: sst.podName,
          ctId: sst.ctId,
          kind: 'screen',
          title: sst.title,
          mime: 'image/jpeg',
          imageBytes: res.jpegBytes,
          width: res.width,
          height: res.height,
          whenStr: nowStr,
          codec: res.codec,
          isLive: true,
        );
        _podLatestItem[sst.podId] = item;
        if (!sst.snapshotEmitted) {
          sst.snapshotEmitted = true;
          _emit('shared_image', {'item': item});
          _emit('log', {
            'level': 'info',
            'text': '🖥 تصویر صفحه نمایش استاد دریافت شد (${res.width}×${res.height}, ${res.codec})',
          });
        } else {
          _emit('shared_frame', {'item': item});
        }
      }).catchError((_) {
        sst.decodingBusy = false;
      }));
    }
  }

  Future<({Uint8List? bytes, String finalUrl, String error})> _downloadFirstValid(
    List<String> urls, {
    required bool expectPdf,
  }) async {
    final client = HttpCookieClient();
    final errors = <String>[];
    final referer = 'https://$host$path';

    for (final url in urls) {
      if (_stopped) return (bytes: null, finalUrl: '', error: 'stopped');
      try {
        final resp = await client.request(
          'GET',
          url,
          extraHeaders: {
            'Cookie': 'BREEZESESSION=$session',
            'Accept': 'image/avif,image/webp,image/apng,image/*,application/pdf,*/*;q=0.8',
          },
          referer: referer,
          followRedirects: true,
          maxRedirects: 5,
          timeout: const Duration(seconds: 25),
          retries: 1,
        );
        final body = Uint8List.fromList(resp.bodyBytes);
        final ctype = (resp.headers['content-type'] ?? '').toLowerCase();
        if (resp.statusCode != 200 || body.isEmpty) {
          errors.add('HTTP ${resp.statusCode} (${_sanitizeUrlForLog(url)})');
          continue;
        }
        if (expectPdf) {
          if (isPdfBytes(body) || ctype.contains('pdf')) {
            return (bytes: body, finalUrl: resp.finalUrl, error: '');
          }
          errors.add('not-pdf($ctype,${body.length}B)');
          continue;
        }
        final mime = detectImageMime(body);
        if (mime != null) {
          return (bytes: body, finalUrl: resp.finalUrl, error: '');
        }
        errors.add('not-image($ctype,${body.length}B)');
      } catch (e) {
        final msg = '$e';
        errors.add(msg.length > 80 ? msg.substring(0, 80) : msg);
      }
    }
    return (
      bytes: null,
      finalUrl: '',
      error: errors.isEmpty ? 'download-failed' : errors.take(3).join(' | '),
    );
  }

  WhiteboardCanvasRenderer _getWbRenderer(String wbId, [String? pageId]) {
    final wn = normalizeAcId(wbId);
    final pid = pageId != null ? normalizeAcId(pageId) : (_wbPages[wn] ?? '1');
    final key = '$wn:${pid.isEmpty ? '1' : pid}';
    return _wbRenderers.putIfAbsent(key, () => WhiteboardCanvasRenderer());
  }

  Future<Uint8List> _compositePodOverlayIfAny(String podId, Uint8List baseBytes) async {
    final wbId = _podOverlayWb[podId];
    if (wbId == null || wbId.isEmpty) return baseBytes;
    final curPage = _wbPages[wbId];
    if (curPage == null || curPage.isEmpty) return baseBytes;
    final r = _wbRenderers['$wbId:$curPage'];
    if (r == null || r.shapeCount == 0) return baseBytes;
    final res = await r.render(backgroundBytes: baseBytes);
    return (res.ok && res.bytes.isNotEmpty) ? res.bytes : baseBytes;
  }

  Future<({int width, int height})> _probeImageDimensions(Uint8List bytes) async {
    try {
      final codec = await ui.instantiateImageCodec(bytes);
      final frame = await codec.getNextFrame();
      final w = frame.image.width;
      final h = frame.image.height;
      frame.image.dispose();
      return (width: w, height: h);
    } catch (_) {
      return (width: 0, height: 0);
    }
  }

  Future<void> _fetchAndEmitImage(
    int gen,
    String podId,
    String ctId,
    String title,
    List<String> urls, {
    String kind = 'image',
    String fileKey = '',
  }) async {
    if (_stopped || gen != _sessionGen) return;
    final podName = sharePods[podId] ?? fileSharePods[podId] ?? 'Share $podId';
    final res = await _downloadFirstValid(urls, expectPdf: false);
    if (_stopped || gen != _sessionGen) return;
    final raw = res.bytes;
    if (raw == null || raw.isEmpty) {
      _emit('shared_state', {
        'status': SharedMediaStatus(
          podId: podId,
          podName: podName,
          ctId: ctId,
          kind: kind,
          status: 'error',
          title: title,
          text: 'خطا در دریافت تصویر «$title»: ${res.error}',
        ),
      });
      _emit('log', {'level': 'warn', 'text': 'دریافت تصویر اشتراکی «$title» ناموفق بود: ${res.error}'});
      return;
    }

    final mime = detectImageMime(raw) ?? 'image/png';
    final dims = await _probeImageDimensions(raw);
    if (_stopped || gen != _sessionGen) return;
    if (sharePods.containsKey(podId)) {
      _podBaseImage[podId] = raw;
    }
    final displayBytes = await _compositePodOverlayIfAny(podId, raw);
    if (_stopped || gen != _sessionGen) return;

    final item = SharedClassItem(
      id: '${kind}_${podId}_${ctId.isNotEmpty ? ctId : fileKey}_${raw.length}',
      podId: podId,
      podName: podName,
      ctId: ctId,
      kind: kind,
      title: title.isNotEmpty ? title : 'تصویر اشتراک‌گذاری‌شده',
      mime: identical(displayBytes, raw) ? mime : 'image/png',
      imageBytes: displayBytes,
      width: dims.width,
      height: dims.height,
      whenStr: formatTimeHms(toIranTime(DateTime.now())),
      sourceUrl: res.finalUrl,
      isLive: false,
    );
    if (sharePods.containsKey(podId)) {
      _podLatestItem[podId] = item;
    }
    _emit('shared_image', {'item': item});
    _emit('log', {
      'level': 'info',
      'text': '🖼 تصویر اشتراکی دریافت شد: «${item.title}» (${dims.width}×${dims.height})',
    });
  }

  Future<void> _fetchAndEmitPdf(
    int gen,
    String podId,
    String ctId,
    String title,
    List<String> urls,
  ) async {
    if (_stopped || gen != _sessionGen) return;
    final podName = sharePods[podId] ?? fileSharePods[podId] ?? 'Share $podId';
    final res = await _downloadFirstValid(urls, expectPdf: true);
    if (_stopped || gen != _sessionGen) return;
    final raw = res.bytes;
    if (raw == null || !isPdfBytes(raw)) {
      _emit('shared_state', {
        'status': SharedMediaStatus(
          podId: podId,
          podName: podName,
          ctId: ctId,
          kind: 'pdf',
          status: 'error',
          title: title,
          text: 'خطا در دریافت سند PDF «$title»: ${res.error}',
        ),
      });
      _emit('log', {'level': 'warn', 'text': 'دریافت PDF اشتراکی «$title» ناموفق بود: ${res.error}'});
      return;
    }

    final docId = '${accountId}_${gen}_$ctId';
    final opened = await platform.openPdfDocument(docId, raw);
    if (_stopped || gen != _sessionGen) {
      unawaited(platform.closePdfDocument(docId));
      return;
    }
    if (!opened.ok || opened.pageCount <= 0) {
      _emit('shared_state', {
        'status': SharedMediaStatus(
          podId: podId,
          podName: podName,
          ctId: ctId,
          kind: 'pdf',
          status: 'error',
          title: title,
          text: 'فایل PDF «$title» دریافت شد اما رندر صفحه ناموفق بود (${opened.error}).',
        ),
      });
      _emit('log', {
        'level': 'warn',
        'text': 'سند PDF «$title» دریافت شد اما رندر صفحه ناموفق بود: ${opened.error}',
      });
      return;
    }

    final old = _pdfDocs[ctId];
    if (old != null && old.docId != docId) {
      unawaited(platform.closePdfDocument(old.docId));
    }
    _pdfDocs[ctId] = (
      docId: docId,
      title: title.isNotEmpty ? title : 'اسلاید / سند PDF',
      pageCount: opened.pageCount,
    );
    _pdfPodMap[ctId] = podId;
    final pageNum = _pdfPages[ctId] ?? 1;
    await _renderAndEmitPdfPage(
      gen,
      podId,
      ctId,
      pageNum,
      fromInstructor: true,
      sourceUrl: res.finalUrl,
    );
  }

  Future<void> _renderAndEmitPdfPage(
    int gen,
    String podId,
    String ctId,
    int page1Based, {
    required bool fromInstructor,
    String sourceUrl = '',
  }) async {
    if (_stopped || gen != _sessionGen) return;
    final doc = _pdfDocs[ctId];
    if (doc == null || doc.pageCount <= 0) return;

    final rendered = await platform.renderPdfPage(doc.docId, page1Based, maxWidth: 1440);
    if (!rendered.ok || rendered.bytes.isEmpty || _stopped || gen != _sessionGen) return;

    final podName = sharePods[podId] ?? fileSharePods[podId] ?? 'Share $podId';
    if (sharePods.containsKey(podId)) {
      _podBaseImage[podId] = rendered.bytes;
    }
    final displayBytes = await _compositePodOverlayIfAny(podId, rendered.bytes);
    if (_stopped || gen != _sessionGen) return;

    final item = SharedClassItem(
      id: 'pdf_${podId}_${ctId}_p${rendered.pageNum}',
      podId: podId,
      podName: podName,
      ctId: ctId,
      kind: 'pdf',
      title: doc.title,
      mime: 'image/png',
      imageBytes: displayBytes,
      width: rendered.width,
      height: rendered.height,
      whenStr: formatTimeHms(toIranTime(DateTime.now())),
      sourceUrl: sourceUrl,
      pageNum: rendered.pageNum,
      pageCount: rendered.pageCount,
      isLive: false,
    );
    if (sharePods.containsKey(podId)) {
      _podLatestItem[podId] = item;
    }
    _emit('shared_image', {'item': item});
    if (fromInstructor) {
      _emit('log', {
        'level': 'info',
        'text':
            '📄 اسلاید / سند «${doc.title}» — صفحه ${toPersianDigits(rendered.pageNum)} از ${toPersianDigits(rendered.pageCount)}',
      });
    }
  }

  void _subscribeWhiteboardSo(
    WebSocket ws,
    String wbId,
    String podId,
    String title, {
    required bool overlay,
  }) {
    final wn = normalizeAcId(wbId);
    if (wn.isEmpty || wn == '0') return;
    _wbMeta[wn] = (podId: podId, overlay: overlay, title: title.isNotEmpty ? title : 'وایت‌بورد کلاس');
    if (overlay) {
      _podOverlayWb[podId] = wn;
    }
    final soName = 'public/all/${wn}_WB8';
    if (_subscribedWbSos.add(soName)) {
      _wsSend(ws, {
        'type': 'NCFunc',
        'method': 'createAndConnectSharedObject',
        'soName': soName,
        'persistence': true,
      });
    }
  }

  void _scheduleWhiteboardRender(String wbId) {
    final wn = normalizeAcId(wbId);
    if (wn.isEmpty || _stopped) return;
    _wbDebounceTimers[wn]?.cancel();
    final gen = _sessionGen;
    _wbDebounceTimers[wn] = Timer(const Duration(milliseconds: 90), () {
      _wbDebounceTimers.remove(wn);
      if (_stopped || gen != _sessionGen) return;
      unawaited(_emitWhiteboardRender(wn, gen));
    });
  }

  Future<void> _emitWhiteboardRender(String wbId, int gen) async {
    if (_stopped || gen != _sessionGen) return;
    final wn = normalizeAcId(wbId);
    final pageId = _wbPages[wn] ?? '1';
    final r = _wbRenderers['$wn:$pageId'];
    final meta = _wbMeta[wn];
    if (r == null || meta == null) return;

    final podId = meta.podId;
    final isOverlay = meta.overlay;
    final bg = isOverlay ? _podBaseImage[podId] : null;
    if (isOverlay) {
      if (bg == null || bg.isEmpty) return;
      if (r.shapeCount == 0) {
        final baseItem = _podLatestItem[podId];
        if (baseItem != null) {
          _emit('shared_image', {
            'item': baseItem.copyWith(
              imageBytes: bg,
              whenStr: formatTimeHms(toIranTime(DateTime.now())),
            ),
          });
        }
        return;
      }
    }

    final rendered = await r.render(backgroundBytes: bg);
    if (!rendered.ok || rendered.bytes.isEmpty || _stopped || gen != _sessionGen) return;

    if (isOverlay) {
      final baseItem = _podLatestItem[podId];
      if (baseItem != null) {
        final updated = baseItem.copyWith(
          imageBytes: rendered.bytes,
          mime: 'image/png',
          width: rendered.width,
          height: rendered.height,
          whenStr: formatTimeHms(toIranTime(DateTime.now())),
        );
        _podLatestItem[podId] = updated;
        _emit('shared_image', {'item': updated});
        return;
      }
    }

    final podName = sharePods[podId] ?? 'Share $podId';
    _emit('shared_image', {
      'item': SharedClassItem(
        id: 'wb_${podId}_${wn}_$pageId',
        podId: podId,
        podName: podName,
        ctId: wn,
        kind: 'whiteboard',
        title: meta.title,
        mime: 'image/png',
        imageBytes: rendered.bytes,
        width: rendered.width,
        height: rendered.height,
        whenStr: formatTimeHms(toIranTime(DateTime.now())),
        isLive: false,
      ),
    });
  }

  void _syncSharePodContent(WebSocket ws, String podId) {
    if (!receiveSharedMedia) return;
    final pstate = sharePodState[podId];
    if (pstate == null) return;
    final podName = sharePods[podId] ?? 'Share $podId';
    final ctId = normalizeAcId(pstate['ctID']);
    final ctNum = double.tryParse(ctId) ?? (ctId.isNotEmpty ? 1.0 : 0.0);

    if (ctId.isEmpty || ctNum <= 0) {
      _stopScreenStreamForPod(ws, podId);
      _podOverlayWb.remove(podId);
      if ((pstate['last_sig'] ?? '').isNotEmpty) {
        pstate['last_sig'] = '';
        if (!_hasAnyActiveSharePod()) {
          _emit('shared_state', {
            'status': SharedMediaStatus(
              podId: podId,
              podName: podName,
              ctId: '',
              kind: 'none',
              status: 'stopped',
              title: '',
              text: 'اشتراک‌گذاری متوقف شد.',
            ),
          });
        }
      }
      return;
    }

    final cdesc = contentDb[ctId];
    if (cdesc == null) {
      if (_missingCtLogged.add(ctId)) {
        _emit('log', {
          'level': 'info',
          'text': 'پاد «$podName» محتوای ctID=$ctId را اعلام کرد؛ در انتظار همگام‌سازی ContentDb_so...',
        });
      }
      return;
    }

    var shareType = (cdesc['shareType'] ?? '').toString().trim().toLowerCase();
    if (shareType.isEmpty) {
      if (cdesc['documentDescriptor'] is Map && (cdesc['documentDescriptor'] as Map).isNotEmpty) {
        shareType = 'document';
      } else if (cdesc['screenDescriptor'] is Map && (cdesc['screenDescriptor'] as Map).isNotEmpty) {
        shareType = 'screen';
      } else if (cdesc['whiteboardDescriptor'] is Map &&
          (cdesc['whiteboardDescriptor'] as Map).isNotEmpty) {
        shareType = 'wb';
      }
    }

    // Subscribe overlay whiteboard annotations (wbCTID) if attached
    final wbOverlayId = normalizeAcId(cdesc['wbCTID']);
    if (wbOverlayId.isNotEmpty && wbOverlayId != '0') {
      _subscribeWhiteboardSo(ws, wbOverlayId, podId, 'حاشیه‌نویسی روی تصویر', overlay: true);
    } else {
      _podOverlayWb.remove(podId);
    }

    if (shareType == 'screen') {
      final sdesc = cdesc['screenDescriptor'] is Map
          ? Map<String, dynamic>.from(cdesc['screenDescriptor'])
          : const <String, dynamic>{};
      final streamId = normalizeAcId(sdesc['streamID']);
      pstate['last_sig'] = 'screen:$ctId:$streamId';
      if (streamId.isNotEmpty) {
        _startScreenStream(ws, podId, ctId, streamId, 'اشتراک صفحه نمایش استاد');
      }
      return;
    }

    _stopScreenStreamForPod(ws, podId);

    if (shareType == 'wb') {
      final wdesc = cdesc['whiteboardDescriptor'] is Map
          ? Map<String, dynamic>.from(cdesc['whiteboardDescriptor'])
          : const <String, dynamic>{};
      final wtitle = (wdesc['theName'] ?? 'وایت‌بورد کلاس').toString().trim();
      final sig = 'wb:$ctId';
      if (pstate['last_sig'] != sig) {
        pstate['last_sig'] = sig;
        _emit('shared_state', {
          'status': SharedMediaStatus(
            podId: podId,
            podName: podName,
            ctId: ctId,
            kind: 'whiteboard',
            status: 'active',
            title: wtitle,
            text: 'وایت‌بورد فعال شد: $wtitle',
          ),
        });
      }
      _subscribeWhiteboardSo(ws, ctId, podId, wtitle, overlay: false);
      return;
    }

    if (shareType == 'document') {
      final doc = cdesc['documentDescriptor'] is Map
          ? Map<String, dynamic>.from(cdesc['documentDescriptor'])
          : const <String, dynamic>{};
      final docType = (doc['theType'] ?? '').toString().trim().toLowerCase();
      final docName = (doc['theName'] ?? 'محتوای $ctId').toString().trim();
      final docSuffix = (doc['theSuffix'] ?? '').toString().trim().toLowerCase();
      final theUrl = (doc['theUrl'] ?? '').toString().trim();
      final dlUrl = (doc['downloadUrl'] ?? '').toString().trim();
      final outPath = (doc['contentOutputPath'] ?? '').toString().trim();

      final cleanSuffix = docSuffix.startsWith('.') ? docSuffix.substring(1) : docSuffix;
      final isImg = docType == 'image' ||
          isImageFilename(docName) ||
          isImageFilename(theUrl) ||
          (cleanSuffix.isNotEmpty && isImageFilename('x.$cleanSuffix'));
      final isPdf = docType == 'pdf2swf' ||
          docType == 'pdf' ||
          docType == 'flashpaper' ||
          isPdfFilename(docName) ||
          isPdfFilename(theUrl) ||
          isPdfFilename(dlUrl) ||
          cleanSuffix == 'pdf';

      final sig = 'doc:$ctId:$docType:$theUrl:$dlUrl:$outPath';
      if (_fetchedShareSigs.contains(sig) && pstate['last_sig'] == sig) return;
      pstate['last_sig'] = sig;

      final ticket = launchParams['ticket'] ?? '';
      final gen = _sessionGen;

      if (isImg) {
        final urls = buildAcDocumentCandidateUrls(
          host: host,
          baseUrl: _baseUrl,
          ticket: ticket,
          doc: doc,
          isPdf: false,
        );
        if (urls.isNotEmpty) {
          _fetchedShareSigs.add(sig);
          _emit('shared_state', {
            'status': SharedMediaStatus(
              podId: podId,
              podName: podName,
              ctId: ctId,
              kind: 'image',
              status: 'loading',
              title: docName,
              text: 'در حال دریافت تصویر «$docName»...',
            ),
          });
          _emit('log', {
            'level': 'info',
            'text': 'در حال دریافت تصویر اشتراکی «$docName» (${toPersianDigits(urls.length)} مسیر)...',
          });
          unawaited(_fetchAndEmitImage(gen, podId, ctId, docName, urls, kind: 'image'));
        } else {
          _emit('log', {'level': 'warn', 'text': 'آدرس دانلود تصویر «$docName» خالی بود.'});
        }
      } else if (isPdf) {
        final pdfSo = 'public/all/${ctId}_pdfContent8';
        if (_subscribedPdfSos.add(pdfSo)) {
          _wsSend(ws, {
            'type': 'NCFunc',
            'method': 'createAndConnectSharedObject',
            'soName': pdfSo,
            'persistence': true,
          });
        }
        final urls = buildAcDocumentCandidateUrls(
          host: host,
          baseUrl: _baseUrl,
          ticket: ticket,
          doc: doc,
          isPdf: true,
        );
        if (urls.isNotEmpty) {
          _fetchedShareSigs.add(sig);
          _emit('shared_state', {
            'status': SharedMediaStatus(
              podId: podId,
              podName: podName,
              ctId: ctId,
              kind: 'pdf',
              status: 'loading',
              title: docName,
              text: 'در حال دریافت فایل PDF «$docName»...',
            ),
          });
          _emit('log', {
            'level': 'info',
            'text': 'در حال دریافت فایل PDF «$docName» (${toPersianDigits(urls.length)} مسیر)...',
          });
          unawaited(_fetchAndEmitPdf(gen, podId, ctId, docName, urls));
        } else {
          _emit('shared_state', {
            'status': SharedMediaStatus(
              podId: podId,
              podName: podName,
              ctId: ctId,
              kind: 'pdf',
              status: 'error',
              title: docName,
              text: 'آدرس دانلود فایل PDF «$docName» یافت نشد.',
            ),
          });
          _emit('log', {
            'level': 'warn',
            'text': 'آدرس دانلود PDF «$docName» در ContentDb_so یافت نشد.',
          });
        }
      } else {
        _emit('shared_state', {
          'status': SharedMediaStatus(
            podId: podId,
            podName: podName,
            ctId: ctId,
            kind: docType.isNotEmpty ? docType : 'document',
            status: 'unsupported',
            title: docName,
            text: 'محتوای اشتراکی «$docName» (${docType.isNotEmpty ? docType : 'document'}) در کلاس فعال است.',
          ),
        });
        _emit('log', {
          'level': 'info',
          'text': 'محتوای اشتراکی غیرتصویری در «$podName»: «$docName» ($docType)',
        });
      }
    }
  }

  void _handleFileShareSync(String podId, List<dynamic> changeList) {
    if (!receiveSharedMedia) return;
    final gen = _sessionGen;
    final podName = fileSharePods[podId] ?? 'Files $podId';
    final ticket = launchParams['ticket'] ?? '';
    for (final rawItem in changeList) {
      if (rawItem is! Map) continue;
      final item = Map<String, dynamic>.from(rawItem);
      final parsed = extractSoItemValue(item);
      if (parsed.slot == null || parsed.code == 'delete' || parsed.code == 'clear') continue;
      if (parsed.value is! Map) continue;
      final val = Map<String, dynamic>.from(parsed.value as Map);
      final fname = (val['name'] ?? '').toString().trim();
      final dlUrl = (val['downloadUrl'] ?? '').toString().trim();
      final scoId = normalizeAcId(val['scoId'] ?? parsed.slot);
      if (fname.isEmpty || dlUrl.isEmpty) continue;
      final fkey = '$podId:$scoId:$dlUrl';
      if (!_seenFileShareKeys.add(fkey)) continue;

      final fullDl = resolveAcUrl('https://$host/', dlUrl);
      final dlWithTicket =
          (ticket.isNotEmpty && !fullDl.contains('ticket=')) ? '$fullDl&ticket=$ticket' : fullDl;
      _emit('shared_file', {
        'pod_id': podId,
        'pod_name': podName,
        'sco_id': scoId,
        'name': fname,
        'download_url': dlWithTicket,
      });

      if (isImageFilename(fname)) {
        unawaited(_fetchAndEmitImage(
          gen,
          podId,
          scoId,
          fname,
          [dlWithTicket, fullDl],
          kind: 'file_image',
          fileKey: fkey,
        ));
      } else if (isPdfFilename(fname)) {
        unawaited(_fetchAndEmitPdf(
          gen,
          podId,
          'file_$scoId',
          fname,
          [dlWithTicket, fullDl],
        ));
      }
    }
  }

  Future<void> _resetMediaAndVoiceState() async {
    _sessionGen++;
    for (final t in _wbDebounceTimers.values) {
      t.cancel();
    }
    _wbDebounceTimers.clear();
    for (final doc in _pdfDocs.values) {
      unawaited(platform.closePdfDocument(doc.docId));
    }
    _pdfDocs.clear();
    for (final sst in _activeScreenStreams.values) {
      unawaited(platform.closeClassVideoStream(sst.streamKey));
    }
    _activeScreenStreams.clear();
    _podScreenNs.clear();
    _activeAudioStreams.clear();
    _streamAudioNs.clear();
    _uidAudioNs.clear();
    voipUsers.clear();
    _stopMyPublishStream(null);
    myRoomUserId = '';
    myRole = 'viewer';
    myEnhancedRights = <String, dynamic>{};
    myUserStatus = 0;
    handRaised = false;
    voipEnabledForParticipants = false;
    hasMicRights = false;
    myMicConnecting = false;
    myMicConnected = false;
    myMicPublishing = false;
    myMicMuted = false;
    _myVoipStreamId = '';
    _myVoipUserObj = <String, dynamic>{};
    sharePods.clear();
    fileSharePods.clear();
    contentDb.clear();
    streamList.clear();
    sharePodState.clear();
    _subscribedPdfSos.clear();
    _subscribedWbSos.clear();
    _pdfPages.clear();
    _pdfPodMap.clear();
    _podBaseImage.clear();
    _podLatestItem.clear();
    _podOverlayWb.clear();
    _wbRenderers.clear();
    _wbPages.clear();
    _wbMeta.clear();
    _seenFileShareKeys.clear();
    _fetchedShareSigs.clear();
    _missingCtLogged.clear();
    await platform.clearClassVoiceAccount(accountId);
  }

  // ---------------------------------------------------------------------------
  // Session Lifecycle, HTTP Launch & WebSocket Loop
  // ---------------------------------------------------------------------------

  Future<Map<String, String>> _fetchCommonInfo() async {
    final client = HttpCookieClient();
    final resp = await client.request(
      'GET',
      'https://$host/api/xml?action=common-info',
      extraHeaders: {'Cookie': 'BREEZESESSION=$session'},
      timeout: const Duration(seconds: 18),
      retries: 1,
    );
    if (resp.statusCode != 200) {
      throw Exception('درخواست common-info با خطای HTTP ${resp.statusCode} برگشت.');
    }
    final info = <String, String>{};
    for (final pair in const [
      ('name', 'user_name'),
      ('login', 'user_login'),
      ('version', 'version'),
    ]) {
      final m = RegExp('<${pair.$1}>([^<]*)</${pair.$1}>').firstMatch(resp.bodyText);
      if (m != null) info[pair.$2] = decodeHtmlEntities(m.group(1) ?? '');
    }
    final mUser = RegExp(r'user-id="([^"]+)"').firstMatch(resp.bodyText);
    if (mUser != null) info['user_id'] = mUser.group(1) ?? '';
    return info;
  }

  Future<({String roomTitle, Map<String, String> params})> _fetchLaunchParams() async {
    final client = HttpCookieClient();
    final q = Uri(queryParameters: {'session': session, 'html-view': 'true'}).query;
    final resp = await client.request(
      'GET',
      'https://$host$path?$q',
      extraHeaders: {'Cookie': 'BREEZESESSION=$session'},
      timeout: const Duration(seconds: 20),
      retries: 1,
    );
    if (resp.statusCode != 200) {
      throw Exception('صفحه ورود به اتاق با کد HTTP ${resp.statusCode} برگشت.');
    }

    final mTitle = RegExp(r'<title[^>]*>(.*?)</title>', caseSensitive: false, dotAll: true)
        .firstMatch(resp.bodyText);
    final title = mTitle != null ? decodeHtmlEntities(mTitle.group(1) ?? '').trim() : path;

    final mSwf = RegExp(r"var\s+swfParam\s*=\s*'([^']+)';").firstMatch(resp.bodyText);
    if (mSwf == null) {
      throw Exception(
        'پارامترهای اتصال اتاق (swfParam) یافت نشد؛ ممکن است توکن Session منقضی شده باشد.',
      );
    }

    final decoded = Uri.decodeComponent(Uri.decodeComponent(mSwf.group(1) ?? ''));
    final params = <String, String>{};
    for (final part in decoded.replaceAll(';', '&').split('&')) {
      final idx = part.indexOf('=');
      if (idx > 0) {
        params[part.substring(0, idx)] = part.substring(idx + 1);
      }
    }
    for (final req in const ['ticket', 'connectors', 'connector_proto', 'appInstance']) {
      if ((params[req] ?? '').isEmpty) {
        throw Exception('پارامتر الزامی $req در اتاق یافت نشد؛ نشست نامعتبر است.');
      }
    }
    return (roomTitle: title, params: params);
  }

  Future<({WebSocket ws, String rtmpUrl})> _openWebSocket(Map<String, String> params) async {
    final connectors = (params['connectors'] ?? '')
        .split(',')
        .map((e) => e.trim())
        .where((e) => e.isNotEmpty)
        .toList();
    final connProtos = _parseProtoList(params['connector_proto'] ?? '', 'wss', 443);
    final edges = (params['edges'] ?? '')
        .split(',')
        .map((e) => e.trim())
        .where((e) => e.isNotEmpty)
        .toList();
    final origins = (params['origins'] ?? '')
        .split(',')
        .map((e) => e.trim())
        .where((e) => e.isNotEmpty)
        .toList();
    final rtmpProtos = _parseProtoList(params['protos'] ?? '', 'rtmp', 1935);
    final appInstance = params['appInstance'] ?? '';

    Object? lastErr;
    for (final connector in connectors) {
      for (final cp in connProtos) {
        try {
          final wsUrl = '${cp.proto}://$connector:${cp.port}';
          WebSocket ws;
          var viaBypass = false;
          final bypassClient = await HttpCookieClient.buildBypassHttpClient(
            useDirectBypass: true,
            timeout: const Duration(seconds: 15),
          );
          try {
            ws = await WebSocket.connect(
              wsUrl,
              customClient: bypassClient,
              headers: {
                'Origin': 'https://$host',
                'Cookie': 'BREEZESESSION=$session',
              },
            ).timeout(const Duration(seconds: 15));
            viaBypass = HttpCookieClient.directProxyResolver != null;
          } catch (_) {
            bypassClient.close(force: true);
            ws = await WebSocket.connect(
              wsUrl,
              headers: {
                'Origin': 'https://$host',
                'Cookie': 'BREEZESESSION=$session',
              },
            ).timeout(const Duration(seconds: 15));
          }

          final edge = edges.isNotEmpty ? edges.first : host;
          final origin = origins.isNotEmpty ? origins.first : '$edge:8506';
          final rp = rtmpProtos.first;
          final rtmpUrl = '${rp.proto}://$edge:${rp.port}/?rtmp://$origin/meetingas3app/$appInstance';

          _emit('ws_connected', {'ws_url': wsUrl, 'bypass': viaBypass});
          _emit('log', {
            'level': 'info',
            'text': 'اتصال WebSocket برقرار شد${viaBypass ? ' (مستقیم / بایپس VPN)' : ''}: $wsUrl',
          });
          return (ws: ws, rtmpUrl: rtmpUrl);
        } catch (e) {
          lastErr = e;
        }
      }
    }
    throw Exception('اتصال به سرور WebSocket ادوبی کانکت ناموفق بود: $lastErr');
  }

  String _makeDedupKey(String podId, Map<String, dynamic> msg) =>
      '$podId|${msg['when'] ?? ''}|${msg['fromPID'] ?? msg['fromName'] ?? ''}|${msg['text'] ?? ''}';

  String _formatWhen(dynamic whenMs) {
    final ms = (whenMs is num) ? whenMs.toInt() : int.tryParse(whenMs?.toString() ?? '');
    if (ms != null && ms > 0) {
      final dt = DateTime.fromMillisecondsSinceEpoch(ms, isUtc: true)
          .add(const Duration(hours: 3, minutes: 30));
      return formatTimeHms(dt);
    }
    return formatTimeHms(toIranTime(DateTime.now()));
  }

  void _handleChatMessage(String podId, Map<String, dynamic> msg, {required bool isHistory}) {
    final typing = (msg['typingStatus'] as num?)?.toInt();
    if (typing != null && _typingStatusCodes.contains(typing)) return;
    final rawText = msg['text']?.toString() ?? '';
    if (rawText.isEmpty) return;

    final key = _makeDedupKey(podId, msg);
    if (!_seenKeys.add(key)) return;

    final whenStr = _formatWhen(msg['when']);
    final sender = (msg['fromName']?.toString() ?? 'ناشناس').trim();
    final recipient = (msg['toName']?.toString() ?? '').trim();
    final rawType = msg['type'];
    final msgType = (rawType is num)
        ? rawType.toInt()
        : (double.tryParse(rawType?.toString() ?? '0')?.toInt() ?? 0);
    if (chatPods.containsKey(podId)) {
      _activeChatPodId = podId;
    }
    final label = chatTypeLabels[msgType] ?? 'پیام';
    final podName = chatPods[podId] ?? 'Chat $podId';
    final fromPid = normalizeAcId(msg['fromPID']);
    final isMe = myUserId != null && myUserId!.isNotEmpty && fromPid == normalizeAcId(myUserId);

    final chatMsg = ChatMessage(
      id: key,
      podId: podId,
      podName: podName,
      whenStr: whenStr,
      sender: sender,
      fromPid: fromPid,
      recipient: recipient,
      type: msgType,
      label: label,
      text: rawText,
      isHistory: isHistory,
      isMe: isMe,
    );

    _emit('message', {'chat_message': chatMsg});

    if (!isHistory && !isMe && msgType == 0) {
      final senderKey = fromPid.isNotEmpty ? fromPid : sender.toLowerCase();
      final toRepeat = repeatDetector.record(
        podId: podId,
        rawText: rawText,
        senderKey: senderKey,
      );
      if (repeatDetector.enabled && repeatDetector.lastStatus.isNotEmpty) {
        _emit('repeat_status', Map<String, dynamic>.from(repeatDetector.lastStatus));
      }
      if (toRepeat != null) {
        final ok = sendChatMessage(podId, toRepeat);
        if (ok) {
          _emit('auto_sent', {
            'pod_id': podId,
            'pod_name': podName,
            'text': toRepeat,
            'count': repeatDetector.threshold,
          });
          _emit('log', {
            'level': 'info',
            'text': '🤖 ارسال خودکار (${repeatDetector.threshold} بار تکرار در $podName): «$toRepeat»',
          });
        } else {
          _emit('log', {
            'level': 'warn',
            'text': '⚠ ربات تکرار «$toRepeat» را تشخیص داد اما ارسال WebSocket ناموفق بود.',
          });
        }
      }
    }
  }

  void _subscribeChatPod(WebSocket ws, String podId, String podName) {
    if (chatPods.containsKey(podId)) return;
    chatPods[podId] = podName;
    _emit('pod_found', {'pod_id': podId, 'pod_name': podName});
    _emit('log', {'level': 'info', 'text': 'پاد چت پیدا شد: $podName (id=$podId)'});

    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'createAndConnectSharedObject',
      'soName': 'public/all/${podId}_message',
      'persistence': false,
    });

    final rid = _nextResponderId++;
    _historyResponders['$rid'] = podId;
    _wsSend(ws, {
      'type': 'NCFunc',
      'method': 'call',
      'method-name': 'clientToServerCall',
      'params': [podId, 'getHistory', <dynamic>[]],
      'responderId': rid,
    });

    if (greetingEnabled && !_greetingSent && greetingText.isNotEmpty && _pendingGreeting == null) {
      _pendingGreeting = (
        podId: podId,
        sendAt: DateTime.now().add(Duration(milliseconds: (greetingDelaySec * 1000).round())),
      );
    }
  }

  void _maybeSendGreeting(bool loggedIn) {
    if (!loggedIn || _greetingSent || !greetingEnabled || greetingText.isEmpty) return;
    final pending = _pendingGreeting;
    if (pending == null || DateTime.now().isBefore(pending.sendAt)) return;
    _pendingGreeting = null;
    final targetPodId = _pickTargetChatPod() ?? pending.podId;
    final ok = sendChatMessage(targetPodId, greetingText);
    if (ok) {
      _greetingSent = true;
      _greetingRetries = 0;
      final podName = chatPods[targetPodId] ?? 'Chat $targetPodId';
      _emit('greeting_sent', {
        'session_hash': sessionHash,
        'pod_id': targetPodId,
        'pod_name': podName,
        'text': greetingText,
      });
      _emit('log', {
        'level': 'info',
        'text': '👋 پیام ورود ارسال شد (یک‌بار در این نشست در $podName): «$greetingText»',
      });
    } else if (_greetingRetries < 2) {
      _greetingRetries++;
      _pendingGreeting = (
        podId: targetPodId,
        sendAt: DateTime.now().add(const Duration(seconds: 2)),
      );
    }
  }

  Future<void> _runSessionOnce() async {
    chatPods.clear();
    _activeChatPodId = null;
    _loggedIn = false;
    _greetingRetries = 0;
    _historyResponders.clear();
    _onlineUsers.clear();
    _userNames.clear();
    _pendingGreeting = null;
    await _resetMediaAndVoiceState();

    _emit('status', {'state': 'connecting', 'text': 'در حال دریافت اطلاعات اتاق...'});
    final launch = await _fetchLaunchParams();
    roomTitle = launch.roomTitle;
    launchParams = Map<String, String>.from(launch.params);
    final rawBase = (launchParams['basepath'] ?? launchParams['basePath'] ?? '').trim();
    _baseUrl = (rawBase.startsWith('http://') || rawBase.startsWith('https://'))
        ? rawBase
        : 'https://$host$path';

    _emit('room_info', {
      'room_title': roomTitle,
      'user_name': myUserName,
      'user_id': myUserId ?? '',
    });
    _emit('log', {'level': 'info', 'text': 'اتاق: $roomTitle'});
    if (_stopped) return;

    final conn = await _openWebSocket(launch.params);
    final ws = conn.ws;
    _activeWs = ws;

    var loggedIn = false;
    var lastActivity = DateTime.now();
    final sessionDone = Completer<void>();

    try {
      _wsSend(ws, {'type': 'WSFunc', 'method': 'startHeartbeat', 'value': true});
      _wsSend(ws, {
        'type': 'NCFunc',
        'method': 'connect',
        'url': conn.rtmpUrl,
        'params': {
          'ticket': launch.params['ticket'],
          'reconnection': false,
          'swfUrl': 'https://$host/common/meetinghtml/index.html?view=mobileHtml',
        },
      });

      _heartbeatTimer?.cancel();
      _heartbeatTimer = Timer.periodic(const Duration(seconds: 2), (_) {
        if (_stopped) {
          if (!sessionDone.isCompleted) sessionDone.complete();
          return;
        }
        if (DateTime.now().difference(lastActivity).inSeconds > 45) {
          if (!sessionDone.isCompleted) {
            sessionDone.completeError(
              TimeoutException('پاسخی از سرور طی ۴۵ ثانیه دریافت نشد.'),
            );
          }
          return;
        }
        _wsSend(ws, {'type': 'WSFunc', 'method': 'startHeartbeat', 'value': true});
        _maybeSendGreeting(loggedIn);
      });

      final sub = ws.listen(
        (dynamic raw) {
          lastActivity = DateTime.now();
          if (raw is Uint8List) {
            _handleWsBinary(raw);
            return;
          }
          if (raw is List<int>) {
            _handleWsBinary(Uint8List.fromList(raw));
            return;
          }
          if (raw is! String) return;
          Map<String, dynamic> obj;
          try {
            final dec = jsonDecode(raw);
            if (dec is! Map) return;
            obj = Map<String, dynamic>.from(dec);
          } catch (_) {
            return;
          }

          final mtype = obj['type']?.toString() ?? '';
          if (mtype == 'WSFunc') return;

          if (mtype == 'NsSync') {
            _handleNsSync(ws, obj);
            return;
          }

          if (mtype == 'NCSink') {
            final method = obj['method']?.toString() ?? '';
            if (method == 'onStatus') {
              final st = obj['status'] is Map ? Map<String, dynamic>.from(obj['status']) : {};
              final code = st['code']?.toString() ?? '';
              if (code == 'NetConnection.Connect.Success') {
                _emit('log', {'level': 'info', 'text': 'ورود به نشست انجام شد؛ در انتظار تأیید لاگین...'});
              } else if (code == 'NetConnection.Connect.Rejected' ||
                  code == 'NetConnection.Connect.Failed' ||
                  code == 'NetConnection.Connect.Closed') {
                final desc = st['description']?.toString() ?? '';
                if (!sessionDone.isCompleted) {
                  sessionDone.completeError(Exception('وضعیت اتصال اتاق: $code ($desc)'));
                }
              }
            } else if (method == 'onCommand') {
              final cmd = obj['command']?.toString() ?? '';
              final cparams = obj['params'] is Map ? Map<String, dynamic>.from(obj['params']) : {};
              if (cmd == 'loginHandler') {
                final arg0 = cparams['arg_0'] is Map ? Map<String, dynamic>.from(cparams['arg_0']) : {};
                if (arg0['command'] == 'accepted') {
                  loggedIn = true;
                  _loggedIn = true;
                  final rUid = normalizeAcId(arg0['userID']);
                  if (rUid.isNotEmpty) myRoomUserId = rUid;
                  _emit('status', {'state': 'connected', 'text': 'متصل — چت، تصاویر و صدای زنده'});
                  _emit('log', {'level': 'info', 'text': 'لاگین تأیید شد. در حال شناسایی پادهای چت و اشتراک‌گذاری...'});
                  _wsSend(ws, {
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'presenters/all/gShell_objects',
                    'persistence': true,
                  });
                  _wsSend(ws, {
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'presenters/all/gShell_users',
                    'persistence': false,
                  });
                  _wsSend(ws, {
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'presenters/all/gShell_advancedUserDescs',
                    'persistence': false,
                  });
                  _wsSend(ws, {
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'public/all/voipParams',
                    'persistence': false,
                  });
                  if (receiveSharedMedia) {
                    _wsSend(ws, {
                      'type': 'NCFunc',
                      'method': 'createAndConnectSharedObject',
                      'soName': 'presenters/all/ContentDb_so',
                      'persistence': true,
                    });
                  }
                  _wsSend(ws, {
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'public/all/streamList',
                    'persistence': false,
                  });
                  _wsSend(ws, {
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'public/all/voipUsers',
                    'persistence': false,
                  });
                  if (receiveVoice) {
                    _wsSend(ws, {
                      'type': 'NCFunc',
                      'method': 'createAndConnectSharedObject',
                      'soName': 'presenters/all/unifiedVoice',
                      'persistence': false,
                    });
                  }
                } else {
                  if (!sessionDone.isCompleted) {
                    sessionDone.completeError(Exception('ورود به اتاق رد شد: $arg0'));
                  }
                }
              } else if (cmd == 'ejected') {
                if (!sessionDone.isCompleted) {
                  sessionDone.completeError(
                    Exception('ارتباط اتاق قطع شد (احتمالاً در دستگاه دیگر باز شده یا کلاس پایان یافته).'),
                  );
                }
              } else if (cmd == 'serverToClientCall') {
                final ns = (cparams['arg_0'] ?? '').toString();
                final fn = (cparams['arg_1'] ?? '').toString();
                final payload = cparams['arg_2'];
                if (fn == 'onReceiveMessage' && ns.startsWith('FtChatClass')) {
                  final podId = ns.substring('FtChatClass'.length);
                  final dynamic msgObj = (payload is List && payload.isNotEmpty) ? payload.first : payload;
                  if (msgObj is Map) {
                    _handleChatMessage(podId, Map<String, dynamic>.from(msgObj), isHistory: false);
                  }
                }
              }
            } else if (method == 'onResponder') {
              final rid = (obj['responderId'] ?? '').toString();
              final podId = _historyResponders.remove(rid);
              if (podId != null) {
                final rparams = obj['params'] is Map ? Map<String, dynamic>.from(obj['params']) : {};
                final arg0 = rparams['arg_0'];
                final history = (arg0 is Map) ? (arg0['history'] ?? arg0) : arg0;
                final msgs = <Map<String, dynamic>>[];
                if (history is Map && history.isNotEmpty) {
                  for (final v in history.values) {
                    if (v is Map) msgs.add(Map<String, dynamic>.from(v));
                  }
                } else if (history is List && history.isNotEmpty) {
                  for (final v in history) {
                    if (v is Map) msgs.add(Map<String, dynamic>.from(v));
                  }
                }
                if (msgs.isNotEmpty) {
                  _activeChatPodId = podId;
                  msgs.sort((a, b) {
                    final aw = (a['when'] is num) ? (a['when'] as num).toDouble() : 0.0;
                    final bw = (b['when'] is num) ? (b['when'] as num).toDouble() : 0.0;
                    return aw.compareTo(bw);
                  });
                  if (historyCount > 0) {
                    final cutoff = (msgs.length - historyCount).clamp(0, msgs.length);
                    for (var i = 0; i < cutoff; i++) {
                      _seenKeys.add(_makeDedupKey(podId, msgs[i]));
                    }
                    for (var i = cutoff; i < msgs.length; i++) {
                      _handleChatMessage(podId, msgs[i], isHistory: true);
                    }
                  } else {
                    for (final m in msgs) {
                      _seenKeys.add(_makeDedupKey(podId, m));
                    }
                  }
                }
              }
            }
          } else if (mtype == 'SOSync') {
            final soName = (obj['name'] ?? '').toString();
            final soMethod = (obj['method'] ?? '').toString();
            final changeList = obj['changeList'] is List ? (obj['changeList'] as List) : const <dynamic>[];

            if (soName == 'presenters/all/gShell_objects' && soMethod == 'onSync') {
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final item = Map<String, dynamic>.from(rawItem);
                final parsed = extractSoItemValue(item);
                if (parsed.slot == null || parsed.code == 'delete' || parsed.code == 'clear') continue;
                if (parsed.value is! Map) continue;
                final podId = parsed.slot!;
                final podData = Map<String, dynamic>.from(parsed.value as Map);
                final ptype = (podData['type'] ?? '').toString();
                if (ptype == 'FtChat') {
                  _subscribeChatPod(ws, podId, (podData['name'] ?? 'Chat $podId').toString());
                } else if (ptype == 'FtContent' && receiveSharedMedia) {
                  _subscribeSharePod(ws, podId, (podData['name'] ?? 'Share $podId').toString());
                } else if (ptype == 'FtFileShare' && receiveSharedMedia) {
                  _subscribeFileSharePod(ws, podId, (podData['name'] ?? 'Files $podId').toString());
                }
              }
            } else if (soName == 'presenters/all/gShell_users' && soMethod == 'onSync') {
              var changed = false;
              var myRightsTouched = false;
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                final uid = normalizeAcId(parsed.slot);
                if (parsed.code == 'clear') {
                  _onlineUsers.clear();
                  _userNames.clear();
                  changed = true;
                } else if (uid.isNotEmpty && parsed.code == 'delete') {
                  _onlineUsers.remove(uid);
                  _userNames.remove(uid);
                  changed = true;
                } else if (uid.isNotEmpty &&
                    (parsed.code == 'change' || parsed.code == 'success' || parsed.code == 'add')) {
                  _onlineUsers.add(uid);
                  if (parsed.value is Map) {
                    final v = Map<String, dynamic>.from(parsed.value as Map);
                    final uname = (v['fullName'] ?? v['name'] ?? '').toString().trim();
                    if (uname.isNotEmpty) _userNames[uid] = uname;
                    if (myRoomUserId.isNotEmpty && uid == normalizeAcId(myRoomUserId)) {
                      if (uname.isNotEmpty && myUserName.isEmpty) myUserName = uname;
                      final role = (v['role'] ?? myRole).toString().trim().toLowerCase();
                      if (role.isNotEmpty) myRole = role;
                      final er = v['enhancedRights'];
                      myEnhancedRights = er is Map ? Map<String, dynamic>.from(er) : <String, dynamic>{};
                      myRightsTouched = true;
                    }
                  }
                  changed = true;
                }
              }
              if (changed) _emit('user_count', {'count': _onlineUsers.length});
              if (myRightsTouched) _recomputeMicRights(ws, announce: true);
            } else if (soName == 'presenters/all/gShell_advancedUserDescs' && soMethod == 'onSync') {
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                final uid = normalizeAcId(parsed.slot);
                if (myRoomUserId.isNotEmpty &&
                    uid == normalizeAcId(myRoomUserId) &&
                    parsed.value is Map) {
                  final v = Map<String, dynamic>.from(parsed.value as Map);
                  final rawSt = v['status'];
                  final stInt = rawSt is num
                      ? rawSt.toInt()
                      : (double.tryParse(rawSt?.toString() ?? '0')?.toInt() ?? 0);
                  myUserStatus = stInt;
                  final newHand = (stInt % 10) == 1;
                  if (newHand != handRaised) {
                    handRaised = newHand;
                    _emitMicState();
                  }
                }
              }
            } else if (soName == 'public/all/voipParams' && soMethod == 'onSync') {
              var touched = false;
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                if (parsed.slot == 'isVoipEnabledForParticipants') {
                  voipEnabledForParticipants =
                      (parsed.code == 'delete' || parsed.code == 'clear')
                          ? false
                          : (parsed.value == true);
                  touched = true;
                }
              }
              if (touched) _recomputeMicRights(ws, announce: true);
            } else if (soName == 'presenters/all/ContentDb_so' && soMethod == 'onSync') {
              final updatedCtIds = <String>{};
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                final slotNorm = normalizeAcId(parsed.slot);
                if (parsed.code == 'clear') {
                  contentDb.clear();
                } else if (slotNorm.isNotEmpty && parsed.code == 'delete') {
                  contentDb.remove(slotNorm);
                } else if (slotNorm.isNotEmpty && parsed.value is Map) {
                  contentDb[slotNorm] = Map<String, dynamic>.from(parsed.value as Map);
                  updatedCtIds.add(slotNorm);
                }
              }
              if (updatedCtIds.isNotEmpty) {
                for (final entry in sharePodState.entries.toList()) {
                  final activeCt = normalizeAcId(entry.value['ctID']);
                  if (activeCt.isNotEmpty && updatedCtIds.contains(activeCt)) {
                    _syncSharePodContent(ws, entry.key);
                  }
                }
              }
            } else if (soName == 'public/all/streamList' && soMethod == 'onSync') {
              final updatedStreams = <String>{};
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                final slotNorm = normalizeAcId(parsed.slot);
                if (parsed.code == 'clear') {
                  streamList.clear();
                  for (final sid in _streamAudioNs.keys.toList()) {
                    _stopAudioStream(ws, sid);
                  }
                  for (final pid in _podScreenNs.keys.toList()) {
                    _stopScreenStreamForPod(ws, pid);
                  }
                } else if (slotNorm.isNotEmpty && parsed.code == 'delete') {
                  streamList.remove(slotNorm);
                  _stopAudioStream(ws, slotNorm);
                  for (final entry in _podScreenNs.entries.toList()) {
                    final sst = _activeScreenStreams[entry.value];
                    if (sst != null && sst.streamId == slotNorm) {
                      _stopScreenStreamForPod(ws, entry.key);
                    }
                  }
                } else if (slotNorm.isNotEmpty && parsed.value is Map) {
                  streamList[slotNorm] = Map<String, dynamic>.from(parsed.value as Map);
                  updatedStreams.add(slotNorm);
                }
              }
              if (updatedStreams.isNotEmpty) {
                for (final entry in sharePodState.entries.toList()) {
                  final activeCt = normalizeAcId(entry.value['ctID']);
                  final cdesc = contentDb[activeCt];
                  if (cdesc != null &&
                      (cdesc['shareType'] ?? '').toString().toLowerCase() == 'screen') {
                    _syncSharePodContent(ws, entry.key);
                  }
                }
                if (receiveSharedMedia && receiveScreenShare) {
                  _syncFallbackScreenStreams(ws);
                }
                if (receiveVoice) {
                  _syncAllVoiceStreams(ws);
                }
                if (_myVoipStreamId.isNotEmpty && updatedStreams.contains(_myVoipStreamId)) {
                  _maybeStartMyPublishStream(ws);
                }
              }
            } else if (soName == 'public/all/voipUsers' && soMethod == 'onSync') {
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                final slotNorm = normalizeAcId(parsed.slot);
                if (parsed.code == 'clear') {
                  voipUsers.clear();
                  for (final sid in _streamAudioNs.keys.toList()) {
                    _stopAudioStream(ws, sid);
                  }
                  if (myMicConnected || myMicConnecting) {
                    _stopMyPublishStream(ws);
                    myMicConnecting = false;
                    myMicConnected = false;
                    _myVoipStreamId = '';
                    _emitMicState();
                  }
                } else if (slotNorm.isNotEmpty && parsed.code == 'delete') {
                  voipUsers.remove(slotNorm);
                  if (_isSelfUid(slotNorm)) {
                    _stopMyPublishStream(ws);
                    myMicConnecting = false;
                    myMicConnected = false;
                    myMicMuted = false;
                    _myVoipStreamId = '';
                    _myVoipUserObj = <String, dynamic>{};
                    _emitMicState();
                  } else {
                    _stopAudioStreamForUid(ws, slotNorm);
                  }
                } else if (slotNorm.isNotEmpty && parsed.value is Map) {
                  final v = Map<String, dynamic>.from(parsed.value as Map);
                  voipUsers[slotNorm] = v;
                  final sid = normalizeAcId(v['streamId']);
                  if (_isSelfUid(slotNorm)) {
                    final prevMuted = myMicMuted;
                    _myVoipUserObj = v;
                    _myVoipStreamId = sid;
                    myMicConnected = true;
                    myMicConnecting = false;
                    final remoteMuted = v['isMuted'] == true;
                    if (remoteMuted != prevMuted) {
                      myMicMuted = remoteMuted;
                      _emit('log', {
                        'level': remoteMuted ? 'warn' : 'info',
                        'text': remoteMuted
                            ? '🔇 میکروفون شما توسط میزبان بی‌صدا شد.'
                            : '🎙 میکروفون شما فعال شد.',
                      });
                    }
                    if (sid.isNotEmpty) _maybeStartMyPublishStream(ws);
                    _emitMicState();
                  } else {
                    final uname = (v['userName'] ?? _userNames[slotNorm] ?? '').toString().trim();
                    if (sid.isNotEmpty && receiveVoice) {
                      _ensureAudioStream(ws, sid, uid: slotNorm, userName: uname);
                    }
                  }
                }
              }
              _emitVoipRoster();
            } else if (soName == 'presenters/all/unifiedVoice' && soMethod == 'onSync') {
              if (receiveVoice) _syncAllVoiceStreams(ws);
            } else if (soName.startsWith('presenters/all/') &&
                soName.endsWith('_Content') &&
                soMethod == 'onSync') {
              final podId =
                  soName.substring('presenters/all/'.length, soName.length - '_Content'.length);
              final pstate = sharePodState.putIfAbsent(
                podId,
                () => <String, String>{'ctID': '', 'sharerID': '', 'last_sig': ''},
              );
              var relevant = false;
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                if (parsed.code == 'clear') {
                  pstate['ctID'] = '';
                  pstate['sharerID'] = '';
                  relevant = true;
                } else if (parsed.slot == 'ctID' || parsed.slot == 'sharerID') {
                  pstate[parsed.slot!] =
                      parsed.code == 'delete' ? '' : normalizeAcId(parsed.value);
                  relevant = true;
                }
              }
              if (relevant) _syncSharePodContent(ws, podId);
            } else if (soName.startsWith('presenters/all/FtFileShare_FileInfo_') &&
                soMethod == 'onSync') {
              final podId = soName.substring('presenters/all/FtFileShare_FileInfo_'.length);
              _handleFileShareSync(podId, changeList);
            } else if (soName.startsWith('public/all/') &&
                soName.endsWith('_pdfContent8') &&
                soMethod == 'onSync') {
              final ctId = normalizeAcId(
                soName.substring('public/all/'.length, soName.length - '_pdfContent8'.length),
              );
              for (final rawItem in changeList) {
                if (rawItem is! Map) continue;
                final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                if (parsed.slot == 'memento' &&
                    parsed.code != 'delete' &&
                    parsed.code != 'clear' &&
                    parsed.value != null) {
                  final newPage = extractPdfPageFromMemento(parsed.value, defaultPage: 1);
                  final prevPage = _pdfPages[ctId];
                  _pdfPages[ctId] = newPage;
                  if (newPage != prevPage && _pdfDocs.containsKey(ctId)) {
                    final podId = _pdfPodMap[ctId] ?? '';
                    unawaited(_renderAndEmitPdfPage(
                      _sessionGen,
                      podId,
                      ctId,
                      newPage,
                      fromInstructor: true,
                    ));
                  }
                }
              }
            } else if (soName.startsWith('public/all/') &&
                soName.contains('_WB8') &&
                soMethod == 'onSync') {
              final rest = soName.substring('public/all/'.length);
              if (rest.endsWith('_WB8')) {
                final wbId = normalizeAcId(rest.substring(0, rest.length - '_WB8'.length));
                for (final rawItem in changeList) {
                  if (rawItem is! Map) continue;
                  final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                  if (parsed.slot == 'currentPage' &&
                      parsed.value != null &&
                      parsed.code != 'delete' &&
                      parsed.code != 'clear') {
                    final pageId = normalizeAcId(parsed.value);
                    if (pageId.isNotEmpty && _wbPages[wbId] != pageId) {
                      _wbPages[wbId] = pageId;
                      _getWbRenderer(wbId, pageId);
                      final shapesSo = 'public/all/${wbId}_WB8_$pageId';
                      if (_subscribedWbSos.add(shapesSo)) {
                        _wsSend(ws, {
                          'type': 'NCFunc',
                          'method': 'createAndConnectSharedObject',
                          'soName': shapesSo,
                          'persistence': true,
                        });
                      } else {
                        _scheduleWhiteboardRender(wbId);
                      }
                    }
                  }
                }
              } else {
                final idx = rest.indexOf('_WB8_');
                if (idx > 0) {
                  final wbId = normalizeAcId(rest.substring(0, idx));
                  final pageId = normalizeAcId(rest.substring(idx + '_WB8_'.length));
                  if (wbId.isNotEmpty && pageId.isNotEmpty) {
                    final r = _getWbRenderer(wbId, pageId);
                    var wbChanged = false;
                    for (final rawItem in changeList) {
                      if (rawItem is! Map) continue;
                      final parsed = extractSoItemValue(Map<String, dynamic>.from(rawItem));
                      if (parsed.slot == 'tID' || parsed.slot == 'lastDepthOnPage') continue;
                      if (parsed.code == 'clear') {
                        r.clear();
                        wbChanged = true;
                      } else if (parsed.slot != null && parsed.code == 'delete') {
                        r.setShape(parsed.slot!, null);
                        wbChanged = true;
                      } else if (parsed.slot != null && parsed.value is Map) {
                        r.setShape(parsed.slot!, Map<String, dynamic>.from(parsed.value as Map));
                        wbChanged = true;
                      }
                    }
                    if (wbChanged && (_wbPages[wbId] ?? pageId) == pageId) {
                      _scheduleWhiteboardRender(wbId);
                    }
                  }
                }
              }
            } else if (soName.startsWith('public/all/') && soName.endsWith('_message')) {
              final podId =
                  soName.substring('public/all/'.length, soName.length - '_message'.length);
              if (soMethod == 'onData') {
                final cmdStr = (obj['cmdString'] ?? '').toString();
                final sparams =
                    obj['params'] is Map ? Map<String, dynamic>.from(obj['params']) : {};
                if (cmdStr == 'message' && sparams['arg_0'] is Map) {
                  _handleChatMessage(
                    podId,
                    Map<String, dynamic>.from(sparams['arg_0']),
                    isHistory: false,
                  );
                } else if (cmdStr == 'clearHistory') {
                  _emit('clear_history', {'pod_id': podId});
                  _emit('log', {'level': 'warn', 'text': 'تاریخچه چت توسط میزبان پاک شد.'});
                }
              }
            }
          }
        },
        onError: (Object err) {
          if (!sessionDone.isCompleted) sessionDone.completeError(err);
        },
        onDone: () {
          if (!sessionDone.isCompleted) {
            if (_stopped) {
              sessionDone.complete();
            } else {
              sessionDone.completeError(Exception('اتصال WebSocket توسط سرور بسته شد.'));
            }
          }
        },
        cancelOnError: true,
      );

      try {
        await sessionDone.future;
      } finally {
        await sub.cancel();
      }
    } finally {
      _loggedIn = false;
      _heartbeatTimer?.cancel();
      _heartbeatTimer = null;
      _activeWs = null;
      await _resetMediaAndVoiceState();
      try {
        await ws.close();
      } catch (_) {}
    }
  }

  Future<void> runForever() async {
    _emit('status', {'state': 'connecting', 'text': 'در حال بررسی نشست (Session)...'});
    try {
      final info = await _fetchCommonInfo();
      myUserId = info['user_id'];
      myUserName = info['user_name'] ?? '';
      if (myUserName.isNotEmpty) {
        _emit('room_info', {
          'room_title': roomTitle,
          'user_name': myUserName,
          'user_id': myUserId ?? '',
        });
        _emit('log', {'level': 'info', 'text': 'ورود با نام: $myUserName'});
      }
    } catch (e) {
      if (_stopped) return;
      _emit('log', {'level': 'warn', 'text': 'هشدار بررسی نشست: $e'});
    }

    var backoffSec = 3;
    while (!_stopped) {
      try {
        await _runSessionOnce();
        backoffSec = 3;
        if (_stopped || !autoReconnect) break;
      } catch (e) {
        if (_stopped) break;
        _emit('status', {'state': 'error', 'text': 'خطای اتصال: $e'});
        _emit('log', {'level': 'error', 'text': '$e'});
        if (!autoReconnect) break;
        _emit('status', {'state': 'reconnecting', 'text': 'تلاش مجدد تا $backoffSec ثانیه دیگر...'});
        for (var i = 0; i < backoffSec * 5; i++) {
          if (_stopped) break;
          await Future<void>.delayed(const Duration(milliseconds: 200));
        }
        backoffSec = (backoffSec * 2).clamp(3, 30);
      }
    }
    _emit('status', {'state': 'disconnected', 'text': 'قطع ارتباط'});
  }
}
