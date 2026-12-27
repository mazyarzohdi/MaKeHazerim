import 'dart:async';
import 'dart:convert';
import 'dart:io';

import '../../core/utils/persian_utils.dart';
import '../../domain/models/app_models.dart';
import '../../domain/services/auto_repeat_engine.dart';
import 'http_cookie_client.dart';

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

typedef AdobeEventCallback = void Function(String eventType, Map<String, dynamic> payload);

/// Full port of Python `AdobeConnectChatWatcher` using pure Dart WebSocket + JSON protocol.
class AdobeConnectWatcher {
  AdobeConnectWatcher({
    required this.host,
    required this.path,
    required this.session,
    required this.onEvent,
    this.historyCount = 10,
    this.autoReconnect = true,
    bool autoRepeat = false,
    int repeatCount = 3,
    double repeatWindow = 60.0,
    double repeatCooldown = 120.0,
    bool repeatDistinctUsers = true,
    this.greetingEnabled = false,
    String greetingText = '',
    bool greetingAlreadySent = false,
    this.greetingDelaySec = 0.8,
  })  : greetingText = greetingText.trim(),
        _greetingSent = greetingAlreadySent,
        sessionHash = makeSessionHash(host, path, session),
        repeatDetector = RepeatDetector(
          enabled: autoRepeat,
          threshold: repeatCount,
          windowSeconds: repeatWindow,
          cooldownSeconds: repeatCooldown,
          distinctUsers: repeatDistinctUsers,
        );

  final String host;
  final String path;
  final String session;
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

  String? myUserId;
  String myUserName = '';
  String roomTitle = '';
  final Set<String> _seenKeys = <String>{};
  final Map<String, String> chatPods = <String, String>{};
  final Map<String, String> _historyResponders = <String, String>{};
  final Set<String> _onlineUsers = <String>{};
  int _nextResponderId = 1;
  bool _stopped = false;
  WebSocket? _activeWs;
  Timer? _heartbeatTimer;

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

  void configureGreeting(bool enabled, String text) {
    greetingEnabled = enabled;
    greetingText = text.trim();
    if (!greetingEnabled || greetingText.isEmpty) {
      _pendingGreeting = null;
    }
  }

  void resetGreetingSent() {
    _greetingSent = false;
  }

  bool sendManualMessage(String text, {String? podId}) {
    final target = (podId != null && podId.isNotEmpty)
        ? podId
        : (chatPods.isNotEmpty ? chatPods.keys.first : null);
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
          final ws = await WebSocket.connect(
            wsUrl,
            headers: {
              'Origin': 'https://$host',
              'Cookie': 'BREEZESESSION=$session',
            },
          ).timeout(const Duration(seconds: 15));

          final edge = edges.isNotEmpty ? edges.first : host;
          final origin = origins.isNotEmpty ? origins.first : '$edge:8506';
          final rp = rtmpProtos.first;
          final rtmpUrl = '${rp.proto}://$edge:${rp.port}/?rtmp://$origin/meetingas3app/$appInstance';

          _emit('ws_connected', {'ws_url': wsUrl});
          _emit('log', {'level': 'info', 'text': 'اتصال WebSocket برقرار شد: $wsUrl'});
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
    final msgType = int.tryParse(msg['type']?.toString() ?? '0') ?? 0;
    final label = chatTypeLabels[msgType] ?? 'پیام';
    final podName = chatPods[podId] ?? 'Chat $podId';
    final fromPid = (msg['fromPID'] ?? '').toString();
    final isMe = myUserId != null && myUserId!.isNotEmpty && fromPid == myUserId;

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

    // Auto-repeat bot: live, public (type=0), non-self messages ONLY
    if (!isHistory && !isMe && msgType == 0) {
      final senderKey = fromPid.isNotEmpty ? fromPid : sender;
      final toRepeat = repeatDetector.record(
        podId: podId,
        rawText: rawText,
        senderKey: senderKey,
      );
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
        }
      }
    }
  }

  void _subscribeChatPod(WebSocket ws, String podId, String podName) {
    if (chatPods.containsKey(podId)) return;
    chatPods[podId] = podName;
    _emit('pod_found', {'pod_id': podId, 'pod_name': podName});
    _emit('log', {'level': 'info', 'text': 'پاد چت پیدا شد: $podName (id=$podId)'});

    ws.add(jsonEncode({
      'type': 'NCFunc',
      'method': 'createAndConnectSharedObject',
      'soName': 'public/all/${podId}_message',
      'persistence': false,
    }));

    final rid = _nextResponderId++;
    _historyResponders['$rid'] = podId;
    ws.add(jsonEncode({
      'type': 'NCFunc',
      'method': 'call',
      'method-name': 'clientToServerCall',
      'params': [podId, 'getHistory', <dynamic>[]],
      'responderId': rid,
    }));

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
    final ok = sendChatMessage(pending.podId, greetingText);
    if (ok) {
      _greetingSent = true;
      final podName = chatPods[pending.podId] ?? 'Chat ${pending.podId}';
      _emit('greeting_sent', {
        'session_hash': sessionHash,
        'pod_id': pending.podId,
        'pod_name': podName,
        'text': greetingText,
      });
      _emit('log', {
        'level': 'info',
        'text': '👋 پیام ورود ارسال شد (یک‌بار در این نشست): «$greetingText»',
      });
    }
  }

  Future<void> _runSessionOnce() async {
    chatPods.clear();
    _historyResponders.clear();
    _onlineUsers.clear();
    _pendingGreeting = null;

    _emit('status', {'state': 'connecting', 'text': 'در حال دریافت اطلاعات اتاق...'});
    final launch = await _fetchLaunchParams();
    roomTitle = launch.roomTitle;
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
      ws.add(jsonEncode({'type': 'WSFunc', 'method': 'startHeartbeat', 'value': true}));
      ws.add(jsonEncode({
        'type': 'NCFunc',
        'method': 'connect',
        'url': conn.rtmpUrl,
        'params': {
          'ticket': launch.params['ticket'],
          'reconnection': false,
          'swfUrl': 'https://$host/common/meetinghtml/index.html?view=mobileHtml',
        },
      }));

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
        try {
          if (ws.readyState == WebSocket.open) {
            ws.add(jsonEncode({'type': 'WSFunc', 'method': 'startHeartbeat', 'value': true}));
          }
        } catch (_) {}
        _maybeSendGreeting(loggedIn);
      });

      final sub = ws.listen(
        (dynamic raw) {
          lastActivity = DateTime.now();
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
                  _emit('status', {'state': 'connected', 'text': 'متصل — در حال دریافت چت‌ها'});
                  _emit('log', {'level': 'info', 'text': 'لاگین تأیید شد. در حال شناسایی پادهای چت...'});
                  ws.add(jsonEncode({
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'presenters/all/gShell_objects',
                    'persistence': true,
                  }));
                  ws.add(jsonEncode({
                    'type': 'NCFunc',
                    'method': 'createAndConnectSharedObject',
                    'soName': 'presenters/all/gShell_users',
                    'persistence': false,
                  }));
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
                final arg0 = rparams['arg_0'] is Map ? Map<String, dynamic>.from(rparams['arg_0']) : {};
                final history = arg0['history'];
                if (history is Map && history.isNotEmpty) {
                  final msgs = history.values
                      .whereType<Map>()
                      .map((m) => Map<String, dynamic>.from(m))
                      .toList();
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
            if (soName == 'presenters/all/gShell_objects' && soMethod == 'onSync') {
              for (final item in (obj['changeList'] as List? ?? const [])) {
                if (item is! Map) continue;
                final podId = (item['name'] ?? '').toString().trim();
                Map<String, dynamic>? podData;
                for (final ck in const ['oldValue', 'newValue', 'value']) {
                  final val = item[ck];
                  if (val is Map) {
                    if (val['arg_0'] is Map) {
                      podData = Map<String, dynamic>.from(val['arg_0']);
                    } else {
                      podData = Map<String, dynamic>.from(val);
                    }
                    break;
                  }
                }
                if (podId.isNotEmpty && podData != null && podData['type'] == 'FtChat') {
                  final podName = (podData['name'] ?? 'Chat $podId').toString();
                  _subscribeChatPod(ws, podId, podName);
                }
              }
            } else if (soName == 'presenters/all/gShell_users' && soMethod == 'onSync') {
              var changed = false;
              for (final item in (obj['changeList'] as List? ?? const [])) {
                if (item is! Map) continue;
                final code = (item['code'] ?? '').toString();
                final uid = (item['name'] ?? '').toString().trim();
                if (code == 'clear') {
                  _onlineUsers.clear();
                  changed = true;
                } else if (uid.isNotEmpty && code == 'delete') {
                  _onlineUsers.remove(uid);
                  changed = true;
                } else if (uid.isNotEmpty &&
                    (code == 'change' || code == 'success' || code == 'add')) {
                  _onlineUsers.add(uid);
                  changed = true;
                }
              }
              if (changed) {
                _emit('user_count', {'count': _onlineUsers.length});
              }
            } else if (soName.startsWith('public/all/') && soName.endsWith('_message')) {
              final podId = soName.substring('public/all/'.length, soName.length - '_message'.length);
              if (soMethod == 'onData') {
                final cmdStr = (obj['cmdString'] ?? '').toString();
                final sparams = obj['params'] is Map ? Map<String, dynamic>.from(obj['params']) : {};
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
      _heartbeatTimer?.cancel();
      _heartbeatTimer = null;
      _activeWs = null;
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
