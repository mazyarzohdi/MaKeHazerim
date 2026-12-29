import 'dart:convert';
import 'dart:io';

import '../../core/utils/persian_utils.dart';
import '../../domain/models/app_models.dart';
import '../services/android_platform_service.dart';

class SettingsRepository {
  SettingsRepository({required this.platform});

  final AndroidPlatformService platform;
  File? _settingsFile;

  Future<File> _file() async {
    if (_settingsFile != null) return _settingsFile!;
    final dir = await platform.getAppDataDir();
    _settingsFile = File('${dir.path}${Platform.pathSeparator}settings.json');
    return _settingsFile!;
  }

  Future<AppSettings> load() async {
    try {
      final f = await _file();
      if (!await f.exists()) return AppSettings();
      final parsed = jsonDecode(await f.readAsString());
      if (parsed is Map<String, dynamic>) {
        return AppSettings.fromJson(parsed);
      }
    } catch (_) {}
    return AppSettings();
  }

  Future<void> save(AppSettings settings) async {
    try {
      final f = await _file();
      await f.parent.create(recursive: true);
      await f.writeAsString(const JsonEncoder.withIndent('  ').convert(settings.toJson()));
    } catch (_) {}
  }

  Future<String> readGeminiApiKey() => platform.secureRead('gemini_api_key');

  Future<void> saveGeminiApiKey(String key) =>
      platform.secureWrite('gemini_api_key', key.trim());

  Future<String> readAccountPassword(String accountId) =>
      platform.secureRead('vadana_pw_$accountId');

  Future<void> saveAccountPassword(String accountId, String password) {
    if (password.isEmpty) return platform.secureDelete('vadana_pw_$accountId');
    return platform.secureWrite('vadana_pw_$accountId', password);
  }

  Future<void> deleteAccountPassword(String accountId) =>
      platform.secureDelete('vadana_pw_$accountId');

  Future<File> vadamapCacheFile() async {
    final dir = await platform.getAppDataDir();
    return File('${dir.path}${Platform.pathSeparator}vadamap_cache.json');
  }
}

class ReportsRepository {
  ReportsRepository({required this.platform});

  static const int maxStoredSessions = 500;
  static const int maxEventsPerSession = 60;
  static const Map<String, String> kindLabels = {
    'auto_repeat': 'ربات تکرار',
    'greeting': 'پیام ورود',
    'manual': 'ارسال دستی',
  };

  final AndroidPlatformService platform;
  final List<BotReportSession> sessions = <BotReportSession>[];
  File? _fileCache;

  Future<File> _file() async {
    if (_fileCache != null) return _fileCache!;
    final dir = await platform.getAppDataDir();
    _fileCache = File('${dir.path}${Platform.pathSeparator}bot_reports.json');
    return _fileCache!;
  }

  Future<void> load() async {
    sessions.clear();
    try {
      final f = await _file();
      if (!await f.exists()) return;
      final parsed = jsonDecode(await f.readAsString());
      final list = parsed is List
          ? parsed
          : (parsed is Map && parsed['sessions'] is List ? parsed['sessions'] as List : const []);
      for (final raw in list) {
        if (raw is Map) {
          sessions.add(BotReportSession.fromJson(Map<String, dynamic>.from(raw)));
        }
      }
    } catch (_) {}
  }

  Future<void> save() async {
    try {
      final f = await _file();
      await f.parent.create(recursive: true);
      final trimmed = sessions.take(maxStoredSessions).map((s) => s.toJson()).toList();
      await f.writeAsString(
        const JsonEncoder.withIndent('  ').convert({'version': 1, 'sessions': trimmed}),
      );
    } catch (_) {}
  }

  Future<int> closeStaleActiveSessions(DateTime iranNow, {String reason = 'خروج از برنامه'}) async {
    var changed = 0;
    final nowEpoch = DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
    for (final s in sessions) {
      if (s.status == 'active') {
        s.status = 'ended';
        if (s.leaveReason.isEmpty) s.leaveReason = reason;
        if (s.leaveTime.isEmpty) s.leaveTime = formatTimeHms(iranNow);
        s.durationSecs ??= (nowEpoch - s.joinEpochSec).clamp(0.0, 86400.0);
        changed++;
      }
    }
    if (changed > 0) await save();
    return changed;
  }

  BotReportSession? getSession(String id) {
    for (final s in sessions) {
      if (s.id == id) return s;
    }
    return null;
  }

  BotReportSession startSession({
    required String entryMode,
    required DateTime iranNow,
    String roomTitle = '',
    String courseTitle = '',
    String host = '',
    String adapter = 'اندروید',
    String localIp = '',
    String accountId = '',
    String accountLabel = '',
  }) {
    final nowEpoch = DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
    final sid = '${DateTime.now().microsecondsSinceEpoch.toRadixString(36)}_${sessions.length}';
    final display = (courseTitle.trim().isNotEmpty
            ? courseTitle
            : (roomTitle.trim().isNotEmpty
                ? roomTitle
                : (host.trim().isNotEmpty ? host : 'کلاس بدون عنوان')))
        .trim();

    final session = BotReportSession(
      id: sid,
      accountId: accountId.trim(),
      accountLabel: accountLabel.trim(),
      courseTitle: courseTitle.trim(),
      roomTitle: roomTitle.trim(),
      displayTitle: display,
      entryMode: entryMode == 'auto' ? 'auto' : 'manual',
      host: host.trim(),
      adapter: adapter.trim(),
      localIp: localIp.trim(),
      userName: '',
      jalaliFull: formatJalaliFull(iranNow),
      jalaliNum: formatJalaliNumeric(iranNow),
      joinIso: iranNow.toIso8601String(),
      joinEpochSec: nowEpoch,
      joinTime: formatTimeHms(iranNow),
      events: [
        BotSessionEvent(
          time: formatTimeHms(iranNow),
          text: 'شروع اتصال (${entryMode == 'auto' ? 'خودکار' : 'دستی'})',
        ),
      ],
    );
    sessions.insert(0, session);
    if (sessions.length > maxStoredSessions) {
      sessions.removeRange(maxStoredSessions, sessions.length);
    }
    save();
    return session;
  }

  void updateMeta(
    String sessionId, {
    String? roomTitle,
    String? userName,
    String? host,
    int? peakUsers,
    int receivedDelta = 0,
    bool persist = true,
  }) {
    final s = getSession(sessionId);
    if (s == null) return;
    var dirty = false;
    if (roomTitle != null && roomTitle.trim().isNotEmpty) {
      s.roomTitle = roomTitle.trim();
      s.displayTitle = (s.courseTitle.isNotEmpty ? s.courseTitle : s.roomTitle).trim();
      dirty = true;
    }
    if (userName != null && userName.trim().isNotEmpty) {
      s.userName = userName.trim();
      dirty = true;
    }
    if (host != null && host.trim().isNotEmpty) {
      s.host = host.trim();
      dirty = true;
    }
    if (peakUsers != null && peakUsers > s.peakUsers) {
      s.peakUsers = peakUsers;
      dirty = true;
    }
    if (receivedDelta != 0) {
      s.receivedCount += receivedDelta;
      dirty = true;
    }
    if (dirty && persist) save();
  }

  void recordMessage({
    required String sessionId,
    required String kind,
    required String text,
    required DateTime iranNow,
    String podName = '',
    int repeatCount = 0,
  }) {
    final s = getSession(sessionId);
    final clean = text.trim();
    if (s == null || clean.isEmpty) return;
    s.sentMessages.add(BotSentMessage(
      kind: kindLabels.containsKey(kind) ? kind : 'manual',
      text: clean,
      podName: podName.trim(),
      repeatCount: repeatCount,
      time: formatTimeHms(iranNow),
      iso: iranNow.toIso8601String(),
    ));
    save();
  }

  void recordEvent(String sessionId, String text, DateTime iranNow, {bool persist = true}) {
    final s = getSession(sessionId);
    if (s == null) return;
    s.events.add(BotSessionEvent(time: formatTimeHms(iranNow), text: text.trim()));
    if (s.events.length > maxEventsPerSession) {
      s.events.removeRange(0, s.events.length - maxEventsPerSession);
    }
    if (persist) save();
  }

  void endSession(String sessionId, DateTime iranNow, {String reason = 'قطع ارتباط'}) {
    final s = getSession(sessionId);
    if (s == null) return;
    final nowEpoch = DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
    s.status = 'ended';
    s.leaveIso = iranNow.toIso8601String();
    s.leaveEpochSec = nowEpoch;
    s.leaveTime = formatTimeHms(iranNow);
    s.leaveReason = reason.isEmpty ? 'قطع ارتباط' : reason;
    s.durationSecs = (nowEpoch - s.joinEpochSec).clamp(0.0, 86400.0);
    recordEvent(sessionId, 'خروج از کلاس (${s.leaveReason})', iranNow, persist: false);
    save();
  }

  void deleteSession(String id) {
    sessions.removeWhere((s) => s.id == id);
    save();
  }

  void clearEnded() {
    sessions.removeWhere((s) => s.status != 'active');
    save();
  }

  ({
    int totalSessions,
    int autoSessions,
    double totalSecs,
    int botMsgs,
    int manualMsgs,
  }) computeStats({String? accountIdFilter}) {
    var totalSecs = 0.0;
    var botMsgs = 0;
    var manualMsgs = 0;
    var autoSessions = 0;
    var count = 0;
    final nowEpoch = DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;

    for (final s in sessions) {
      if (accountIdFilter != null &&
          accountIdFilter.isNotEmpty &&
          s.accountId != accountIdFilter) {
        continue;
      }
      count++;
      if (s.entryMode == 'auto') autoSessions++;
      if (s.status == 'active') {
        totalSecs += (nowEpoch - s.joinEpochSec).clamp(0.0, 86400.0);
      } else {
        totalSecs += (s.durationSecs ?? 0.0).clamp(0.0, 86400.0);
      }
      for (final m in s.sentMessages) {
        if (m.kind == 'auto_repeat' || m.kind == 'greeting') {
          botMsgs++;
        } else {
          manualMsgs++;
        }
      }
    }
    return (
      totalSessions: count,
      autoSessions: autoSessions,
      totalSecs: totalSecs,
      botMsgs: botMsgs,
      manualMsgs: manualMsgs,
    );
  }

  String exportText(List<BotReportSession> items) {
    final nowEpoch = DateTime.now().toUtc().millisecondsSinceEpoch / 1000.0;
    final sb = StringBuffer()
      ..writeln('گزارش فعالیت ربات و کلاس‌ها — $appNameFa')
      ..writeln('تعداد جلسات در این خروجی: ${items.length}')
      ..writeln();

    for (final s in items) {
      final mode = s.entryMode == 'auto' ? 'خودکار' : 'دستی';
      final dur = s.status == 'active'
          ? formatCountdown((nowEpoch - s.joinEpochSec).clamp(0.0, 86400.0))
          : formatCountdown(s.durationSecs ?? 0.0);
      final leave = s.status == 'active' ? 'در حال برگزاری' : (s.leaveTime.isEmpty ? 'نامشخص' : s.leaveTime);
      sb.writeln('=== ${s.displayTitle} ===');
      if (s.accountLabel.isNotEmpty) sb.writeln('اکانت: ${s.accountLabel}');
      sb.writeln('تاریخ: ${s.jalaliFull} (${s.jalaliNum})');
      sb.writeln('نحوه ورود: $mode | ورود: ${s.joinTime} | خروج: $leave | مدت: $dur');
      if (s.leaveReason.isNotEmpty) sb.writeln('دلیل خروج: ${s.leaveReason}');
      sb.writeln('دریافتی: ${s.receivedCount} | اوج کاربران: ${s.peakUsers}');
      if (s.sentMessages.isNotEmpty) {
        sb.writeln('پیام‌های ارسالی (${s.sentMessages.length}):');
        for (final m in s.sentMessages) {
          var k = kindLabels[m.kind] ?? 'پیام';
          if (m.kind == 'auto_repeat' && m.repeatCount > 0) {
            k = '$k ${m.repeatCount}×';
          }
          sb.writeln('  [${m.time}] [$k]: ${m.text}');
        }
      } else {
        sb.writeln('پیام ارسالی: ثبت نشده است.');
      }
      sb.writeln();
    }
    return sb.toString();
  }

  String exportJson(List<BotReportSession> items) =>
      const JsonEncoder.withIndent('  ').convert({
        'app': appNameFa,
        'version': appVersion,
        'sessions': items.map((s) => s.toJson()).toList(),
      });
}

class QuizHistoryRepository {
  QuizHistoryRepository({required this.platform});

  static const int maxStoredAttempts = 200;
  final AndroidPlatformService platform;
  final List<QuizHistoryAttempt> attempts = <QuizHistoryAttempt>[];
  File? _fileCache;

  Future<File> _file() async {
    if (_fileCache != null) return _fileCache!;
    final dir = await platform.getAppDataDir();
    _fileCache = File('${dir.path}${Platform.pathSeparator}quiz_history.json');
    return _fileCache!;
  }

  Future<void> load() async {
    attempts.clear();
    try {
      final f = await _file();
      if (!await f.exists()) return;
      final parsed = jsonDecode(await f.readAsString());
      final list = parsed is List
          ? parsed
          : (parsed is Map && parsed['attempts'] is List ? parsed['attempts'] as List : const []);
      for (final raw in list) {
        if (raw is Map) {
          attempts.add(QuizHistoryAttempt.fromJson(Map<String, dynamic>.from(raw)));
        }
      }
    } catch (_) {}
  }

  Future<void> save() async {
    try {
      final f = await _file();
      await f.parent.create(recursive: true);
      final trimmed = attempts.take(maxStoredAttempts).map((a) => a.toJson()).toList();
      await f.writeAsString(
        const JsonEncoder.withIndent('  ').convert({'version': 1, 'attempts': trimmed}),
      );
    } catch (_) {}
  }

  QuizHistoryAttempt recordCompletedAttempt({
    required int examId,
    required String examTitle,
    required String courseId,
    required String courseTitle,
    required int durationMinutes,
    required int timeUsedSeconds,
    required String serverMessage,
    required List<Map<String, dynamic>> items,
    required DateTime iranNow,
    String accountId = '',
    String accountLabel = '',
  }) {
    final answered = items
        .where((it) => (it['selected_option_text'] ?? '').toString().trim().isNotEmpty)
        .length;
    final total = items.length;
    final rec = QuizHistoryAttempt(
      id: DateTime.now().microsecondsSinceEpoch.toRadixString(36),
      accountId: accountId.trim(),
      accountLabel: accountLabel.trim(),
      examId: examId,
      examTitle: examTitle.trim().isEmpty ? 'آزمون' : examTitle.trim(),
      courseId: courseId.trim(),
      courseTitle: courseTitle.trim(),
      durationMinutes: durationMinutes,
      timeUsedSeconds: timeUsedSeconds < 0 ? 0 : timeUsedSeconds,
      totalQuestions: total,
      answeredCount: answered,
      unansweredCount: (total - answered).clamp(0, total),
      serverMessage: serverMessage.trim(),
      completedAtJalali: formatJalaliFull(iranNow),
      completedAtNum: formatJalaliNumeric(iranNow),
      completedAtTime: formatTimeHms(iranNow),
      completedAtIso: iranNow.toIso8601String(),
      items: items,
    );
    attempts.insert(0, rec);
    if (attempts.length > maxStoredAttempts) {
      attempts.removeRange(maxStoredAttempts, attempts.length);
    }
    save();
    return rec;
  }

  List<QuizHistoryAttempt> searchAttempts({String query = '', int limit = 5}) {
    final q = query.trim().toLowerCase();
    final out = <QuizHistoryAttempt>[];
    for (final a in attempts) {
      if (q.isNotEmpty) {
        final hay = '${a.examTitle} ${a.courseTitle} ${a.completedAtJalali}'.toLowerCase();
        if (!hay.contains(q)) continue;
      }
      out.add(a);
      if (out.length >= limit) break;
    }
    return out;
  }

  Map<String, dynamic> summarizeProgress() {
    final byCourse = <String, Map<String, dynamic>>{};
    for (final a in attempts) {
      final ct = a.courseTitle.isEmpty ? 'سایر دروس' : a.courseTitle;
      final entry = byCourse.putIfAbsent(ct, () => {
            'course_title': ct,
            'completed_quizzes': 0,
            'total_questions': 0,
            'answered_questions': 0,
            'unanswered_questions': 0,
            'total_time_seconds': 0,
            'quizzes': <Map<String, dynamic>>[],
          });
      entry['completed_quizzes'] = (entry['completed_quizzes'] as int) + 1;
      entry['total_questions'] = (entry['total_questions'] as int) + a.totalQuestions;
      entry['answered_questions'] = (entry['answered_questions'] as int) + a.answeredCount;
      entry['unanswered_questions'] = (entry['unanswered_questions'] as int) + a.unansweredCount;
      entry['total_time_seconds'] = (entry['total_time_seconds'] as int) + a.timeUsedSeconds;
      (entry['quizzes'] as List).add({
        'exam_title': a.examTitle,
        'date': a.completedAtNum,
        'answered': a.answeredCount,
        'total': a.totalQuestions,
        'time_used_seconds': a.timeUsedSeconds,
      });
    }
    return {
      'total_completed_quizzes': attempts.length,
      'courses': byCourse.values.toList(),
    };
  }
}

class ChatHistorySessionSummary {
  const ChatHistorySessionSummary({
    required this.id,
    required this.title,
    required this.jalaliDate,
    required this.startedAt,
    required this.messageCount,
  });

  final String id;
  final String title;
  final String jalaliDate;
  final String startedAt;
  final int messageCount;
}

class ChatHistoryRepository {
  ChatHistoryRepository({required this.platform});

  static const int maxSessionsPerAccount = 20;
  static const int maxMessagesPerSession = 300;
  static const int maxStartupRestoreMessages = 250;

  final AndroidPlatformService platform;
  final Map<String, List<Map<String, dynamic>>> _accounts =
      <String, List<Map<String, dynamic>>>{};
  File? _fileCache;
  DateTime _lastSaveAt = DateTime.fromMillisecondsSinceEpoch(0);
  bool _dirty = false;

  Future<File> _file() async {
    if (_fileCache != null) return _fileCache!;
    final dir = await platform.getAppDataDir();
    _fileCache = File('${dir.path}${Platform.pathSeparator}chat_history.json');
    return _fileCache!;
  }

  Future<void> load() async {
    _accounts.clear();
    try {
      final f = await _file();
      if (!await f.exists()) return;
      final parsed = jsonDecode(await f.readAsString());
      if (parsed is! Map || parsed['accounts'] is! Map) return;
      final accs = Map<String, dynamic>.from(parsed['accounts'] as Map);
      accs.forEach((aid, rawEntry) {
        if (rawEntry is Map && rawEntry['sessions'] is List) {
          final list = <Map<String, dynamic>>[];
          for (final s in (rawEntry['sessions'] as List).take(maxSessionsPerAccount)) {
            if (s is Map) {
              list.add(Map<String, dynamic>.from(s));
            }
          }
          _accounts[aid] = list;
        }
      });
    } catch (_) {}
  }

  Future<void> save({bool force = false}) async {
    if (!_dirty && !force) return;
    final now = DateTime.now();
    if (!force && now.difference(_lastSaveAt).inMilliseconds < 1200) return;
    try {
      final f = await _file();
      await f.parent.create(recursive: true);
      final payload = <String, dynamic>{
        'version': 1,
        'accounts': {
          for (final e in _accounts.entries)
            e.key: {'sessions': e.value.take(maxSessionsPerAccount).toList()},
        },
      };
      await f.writeAsString(const JsonEncoder.withIndent('  ').convert(payload));
      _dirty = false;
      _lastSaveAt = now;
    } catch (_) {}
  }

  String startOrResumeSession(
    String accountId, {
    String roomTitle = '',
    String courseTitle = '',
    String host = '',
    required DateTime iranNow,
  }) {
    final sessions = _accounts.putIfAbsent(accountId, () => <Map<String, dynamic>>[]);
    final nowSec = DateTime.now().millisecondsSinceEpoch / 1000.0;
    final title = (courseTitle.trim().isNotEmpty
            ? courseTitle
            : (roomTitle.trim().isNotEmpty ? roomTitle : host))
        .trim();

    if (sessions.isNotEmpty) {
      final latest = sessions.first;
      final latestTitle = ((latest['course_title'] ?? '').toString().trim().isNotEmpty
              ? latest['course_title']
              : ((latest['room_title'] ?? '').toString().trim().isNotEmpty
                  ? latest['room_title']
                  : latest['host']))
          .toString()
          .trim();
      final age = nowSec - ((latest['updated_at'] as num?)?.toDouble() ?? 0.0);
      if (title.isNotEmpty && latestTitle == title && age < 6 * 3600) {
        latest['updated_at'] = nowSec;
        if (roomTitle.trim().isNotEmpty) latest['room_title'] = roomTitle.trim();
        if (courseTitle.trim().isNotEmpty) latest['course_title'] = courseTitle.trim();
        _dirty = true;
        save(force: true);
        return (latest['id'] ?? '').toString();
      }
    }

    final sid = 'ch_${DateTime.now().microsecondsSinceEpoch.toRadixString(36)}';
    sessions.insert(0, <String, dynamic>{
      'id': sid,
      'room_title': roomTitle.trim(),
      'course_title': courseTitle.trim(),
      'host': host.trim(),
      'jalali_date': formatJalaliNumeric(iranNow),
      'started_at': formatTimeHms(iranNow),
      'updated_at': nowSec,
      'messages': <Map<String, dynamic>>[],
    });
    if (sessions.length > maxSessionsPerAccount) {
      sessions.removeRange(maxSessionsPerAccount, sessions.length);
    }
    _dirty = true;
    save(force: true);
    return sid;
  }

  void updateSessionTitle(String accountId, String sessionId, String roomTitle) {
    if (sessionId.isEmpty || roomTitle.trim().isEmpty) return;
    final sessions = _accounts[accountId];
    if (sessions == null) return;
    for (final s in sessions) {
      if (s['id'] == sessionId) {
        s['room_title'] = roomTitle.trim();
        s['updated_at'] = DateTime.now().millisecondsSinceEpoch / 1000.0;
        _dirty = true;
        save();
        return;
      }
    }
  }

  void appendMessage(String accountId, String sessionId, ChatMessage msg) {
    if (msg.isSessionDivider || msg.text.trim().isEmpty) return;
    final sessions = _accounts[accountId];
    if (sessions == null || sessions.isEmpty) return;
    Map<String, dynamic>? target;
    for (final s in sessions) {
      if (s['id'] == sessionId) {
        target = s;
        break;
      }
    }
    target ??= sessions.first;
    final msgs = (target['messages'] as List?)?.cast<dynamic>() ?? <dynamic>[];
    target['messages'] = msgs;
    final dedup = '${msg.podId}|${msg.whenStr}|${msg.fromPid.isNotEmpty ? msg.fromPid : msg.sender}|${msg.text}';
    final startCheck = msgs.length > 60 ? msgs.length - 60 : 0;
    for (var i = startCheck; i < msgs.length; i++) {
      final m = msgs[i];
      if (m is Map) {
        final k = '${m['pod_id'] ?? ''}|${m['when_str'] ?? ''}|'
            '${(m['from_pid'] ?? '').toString().isNotEmpty ? m['from_pid'] : (m['sender'] ?? '')}|'
            '${m['text'] ?? ''}';
        if (k == dedup) return;
      }
    }
    msgs.add(msg.toJson());
    if (msgs.length > maxMessagesPerSession) {
      msgs.removeRange(0, msgs.length - maxMessagesPerSession);
    }
    target['updated_at'] = DateTime.now().millisecondsSinceEpoch / 1000.0;
    _dirty = true;
    save();
  }

  List<ChatHistorySessionSummary> getSessions(String accountId) {
    final sessions = _accounts[accountId] ?? const <Map<String, dynamic>>[];
    final out = <ChatHistorySessionSummary>[];
    for (final s in sessions) {
      final msgs = (s['messages'] as List?) ?? const [];
      if (msgs.isEmpty) continue;
      final ct = (s['course_title'] ?? '').toString().trim();
      final rt = (s['room_title'] ?? '').toString().trim();
      final h = (s['host'] ?? '').toString().trim();
      out.add(ChatHistorySessionSummary(
        id: (s['id'] ?? '').toString(),
        title: ct.isNotEmpty ? ct : (rt.isNotEmpty ? rt : (h.isNotEmpty ? h : 'کلاس')),
        jalaliDate: (s['jalali_date'] ?? '').toString(),
        startedAt: (s['started_at'] ?? '').toString(),
        messageCount: msgs.length,
      ));
    }
    return out;
  }

  List<ChatMessage> getSessionMessages(String accountId, String sessionId) {
    final sessions = _accounts[accountId] ?? const <Map<String, dynamic>>[];
    for (final s in sessions) {
      if (s['id'] == sessionId) {
        final msgs = (s['messages'] as List?) ?? const [];
        return msgs
            .whereType<Map>()
            .map((m) => ChatMessage.fromJson(Map<String, dynamic>.from(m)))
            .toList();
      }
    }
    return const <ChatMessage>[];
  }

  List<ChatMessage> getRecentMessagesForStartup(
    String accountId, {
    int maxSessions = 3,
  }) {
    final sessions = (_accounts[accountId] ?? const <Map<String, dynamic>>[])
        .where((s) => ((s['messages'] as List?) ?? const []).isNotEmpty)
        .take(maxSessions)
        .toList()
        .reversed
        .toList();
    if (sessions.isEmpty) return const <ChatMessage>[];

    final out = <ChatMessage>[];
    for (final s in sessions) {
      final ct = (s['course_title'] ?? '').toString().trim();
      final rt = (s['room_title'] ?? '').toString().trim();
      final h = (s['host'] ?? '').toString().trim();
      final title = ct.isNotEmpty ? ct : (rt.isNotEmpty ? rt : (h.isNotEmpty ? h : 'کلاس قبلی'));
      final jdate = (s['jalali_date'] ?? '').toString().trim();
      final stTime = (s['started_at'] ?? '').toString().trim();
      final meta = [title, if (jdate.isNotEmpty) jdate, if (stTime.isNotEmpty) stTime].join(' • ');
      out.add(ChatMessage(
        id: 'div_${s['id']}',
        podId: '',
        podName: '',
        whenStr: stTime,
        sender: 'تاریخچه چت',
        fromPid: 'history_divider',
        recipient: '',
        type: 4,
        label: 'چت قبلی',
        text: 'تاریخچه جلسه: $meta',
        isHistory: true,
        isMe: false,
        isAutoBot: true,
        isSessionDivider: true,
      ));
      for (final m in ((s['messages'] as List?) ?? const []).whereType<Map>()) {
        out.add(ChatMessage.fromJson(Map<String, dynamic>.from(m)));
      }
    }
    if (out.length > maxStartupRestoreMessages) {
      return out.sublist(out.length - maxStartupRestoreMessages);
    }
    return out;
  }

  Future<void> clearAccountHistory(String accountId) async {
    _accounts.remove(accountId);
    _dirty = true;
    await save(force: true);
  }
}
