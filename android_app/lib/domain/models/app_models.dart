import 'dart:typed_data';

import '../../core/utils/persian_utils.dart';

// ---------------------------------------------------------------------------
// Schedule & Vadana Models
// ---------------------------------------------------------------------------

class ClassSlot {
  const ClassSlot({
    required this.weekday,
    required this.startHour,
    required this.startMin,
    required this.endHour,
    required this.endMin,
    this.raw = '',
  });

  final int weekday; // 0=شنبه .. 6=جمعه
  final int startHour;
  final int startMin;
  final int endHour;
  final int endMin;
  final String raw;

  String get weekdayName =>
      (weekday >= 0 && weekday < weekdayNamesFa.length) ? weekdayNamesFa[weekday] : '';

  int get startTotalMins => startHour * 60 + startMin;
  int get endTotalMins => endHour * 60 + endMin;

  String get timeRangeStr =>
      '${startHour.toString().padLeft(2, '0')}:${startMin.toString().padLeft(2, '0')} '
      'تا ${endHour.toString().padLeft(2, '0')}:${endMin.toString().padLeft(2, '0')}';

  String get displayFa => '$weekdayName: ${toPersianDigits(timeRangeStr)}';

  Map<String, dynamic> toJson() => {
        'weekday': weekday,
        'start_hour': startHour,
        'start_min': startMin,
        'end_hour': endHour,
        'end_min': endMin,
        'raw': raw,
      };

  factory ClassSlot.fromJson(Map<String, dynamic> d) => ClassSlot(
        weekday: (d['weekday'] as num?)?.toInt() ?? 0,
        startHour: (d['start_hour'] as num?)?.toInt() ?? 0,
        startMin: (d['start_min'] as num?)?.toInt() ?? 0,
        endHour: (d['end_hour'] as num?)?.toInt() ?? 0,
        endMin: (d['end_min'] as num?)?.toInt() ?? 0,
        raw: (d['raw'] ?? '').toString(),
      );
}

class CourseInfo {
  CourseInfo({
    required this.courseId,
    required this.title,
    required this.url,
    List<ClassSlot>? slots,
    this.joinUrl = '',
  }) : slots = slots ?? <ClassSlot>[];

  final String courseId;
  final String title;
  final String url;
  final List<ClassSlot> slots;
  String joinUrl;

  Map<String, dynamic> toJson() => {
        'course_id': courseId,
        'title': title,
        'url': url,
        'slots': slots.map((s) => s.toJson()).toList(),
        'join_url': joinUrl,
      };

  factory CourseInfo.fromJson(Map<String, dynamic> d) => CourseInfo(
        courseId: (d['course_id'] ?? '').toString(),
        title: (d['title'] ?? '').toString(),
        url: (d['url'] ?? '').toString(),
        slots: ((d['slots'] as List?) ?? const [])
            .whereType<Map>()
            .map((m) => ClassSlot.fromJson(Map<String, dynamic>.from(m)))
            .toList(),
        joinUrl: (d['join_url'] ?? '').toString(),
      );
}

class ActiveOccurrence {
  const ActiveOccurrence({
    required this.course,
    required this.slot,
    required this.startDt,
    required this.endDt,
    required this.secondsUntilStart,
    required this.isActive,
  });

  final CourseInfo course;
  final ClassSlot slot;
  final DateTime startDt;
  final DateTime endDt;
  final double secondsUntilStart;
  final bool isActive;
}

class VadamapTerm {
  const VadamapTerm({
    required this.title,
    required this.url,
    required this.active,
  });

  final String title;
  final String url;
  final bool active;

  factory VadamapTerm.fromJson(Map<String, dynamic> d) => VadamapTerm(
        title: (d['title'] ?? '').toString(),
        url: (d['url'] ?? '').toString(),
        active: d['active'] == true,
      );
}

class VadamapUnit {
  const VadamapUnit({
    required this.provinceId,
    required this.provinceName,
    required this.unitId,
    required this.unitName,
    required this.terms,
  });

  final String provinceId;
  final String provinceName;
  final String unitId;
  final String unitName;
  final List<VadamapTerm> terms;
}

// ---------------------------------------------------------------------------
// Live Chat Models
// ---------------------------------------------------------------------------

class ChatMessage {
  const ChatMessage({
    required this.id,
    required this.podId,
    required this.podName,
    required this.whenStr,
    required this.sender,
    required this.fromPid,
    required this.recipient,
    required this.type,
    required this.label,
    required this.text,
    required this.isHistory,
    required this.isMe,
    this.isAutoBot = false,
    this.isSessionDivider = false,
  });

  final String id;
  final String podId;
  final String podName;
  final String whenStr;
  final String sender;
  final String fromPid;
  final String recipient;
  final int type; // 0=public, 1=presenters, 2=private, 4=status, 5=hosts
  final String label;
  final String text;
  final bool isHistory;
  final bool isMe;
  final bool isAutoBot;
  final bool isSessionDivider;

  Map<String, dynamic> toJson() => {
        'id': id,
        'pod_id': podId,
        'pod_name': podName,
        'when_str': whenStr,
        'sender': sender,
        'from_pid': fromPid,
        'recipient': recipient,
        'type': type,
        'label': label,
        'text': text,
        'is_history': true,
        'is_me': isMe,
        'is_auto_bot': isAutoBot,
        'is_session_divider': isSessionDivider,
      };

  factory ChatMessage.fromJson(Map<String, dynamic> d) => ChatMessage(
        id: (d['id'] ?? '').toString(),
        podId: (d['pod_id'] ?? '').toString(),
        podName: (d['pod_name'] ?? '').toString(),
        whenStr: (d['when_str'] ?? '').toString(),
        sender: (d['sender'] ?? 'ناشناس').toString(),
        fromPid: (d['from_pid'] ?? '').toString(),
        recipient: (d['recipient'] ?? '').toString(),
        type: (d['type'] as num?)?.toInt() ?? 0,
        label: (d['label'] ?? 'پیام').toString(),
        text: (d['text'] ?? '').toString(),
        isHistory: d['is_history'] != false,
        isMe: d['is_me'] == true,
        isAutoBot: d['is_auto_bot'] == true,
        isSessionDivider: d['is_session_divider'] == true,
      );
}

// ---------------------------------------------------------------------------
// Quiz & Active Exam Models
// ---------------------------------------------------------------------------

class QuizInfo {
  const QuizInfo({
    required this.courseId,
    required this.courseTitle,
    required this.title,
    required this.statusText,
    required this.joinUrl,
    this.kind = 'zabanquiz',
  });

  final String courseId;
  final String courseTitle;
  final String title;
  final String statusText;
  final String joinUrl;
  final String kind; // 'zabanquiz' | 'moodle_quiz'

  String get uniqueKey => '$courseId|$joinUrl';
}

class QuizSessionInfo {
  const QuizSessionInfo({
    required this.quiz,
    required this.appToken,
    required this.studentName,
    required this.studentNumber,
    required this.examId,
    required this.examTitle,
    required this.durationMinutes,
    required this.totalQuestions,
    required this.allowBacktracking,
    required this.rules,
    this.expiresAt = 0,
  });

  final QuizInfo quiz;
  final String appToken;
  final String studentName;
  final String studentNumber;
  final int examId;
  final String examTitle;
  final int durationMinutes;
  final int totalQuestions;
  final bool allowBacktracking;
  final List<String> rules;
  final int expiresAt;
}

class QuizOption {
  const QuizOption({required this.id, required this.text});

  final String id;
  final String text;

  Map<String, dynamic> toJson() => {'id': id, 'text': text};
}

class QuizQuestion {
  const QuizQuestion({
    required this.id,
    required this.number,
    required this.title,
    required this.options,
    this.imageUrl = '',
  });

  final String id;
  final int number;
  final String title;
  final List<QuizOption> options;
  final String imageUrl;
}

class QuizAttemptState {
  const QuizAttemptState({
    required this.attemptId,
    required this.remainingTimeSeconds,
    required this.currentSequence,
    required this.allowBacktracking,
    required this.questions,
    required this.savedAnswers,
    required this.fetchedAt,
  });

  final String attemptId;
  final int remainingTimeSeconds;
  final int currentSequence;
  final bool allowBacktracking;
  final List<QuizQuestion> questions;
  final Map<String, String> savedAnswers;
  final DateTime fetchedAt;
}

class PendingExamAction {
  const PendingExamAction({
    required this.requestId,
    required this.action,
    required this.questionId,
    required this.questionNumber,
    this.optionId = '',
    this.optionNumber = 0,
    this.optionText = '',
    this.direction = '',
    this.saveOption = true,
    this.goNext = false,
    this.reason = '',
  });

  final String requestId;
  final String action; // 'select' | 'clear' | 'navigate'
  final String questionId;
  final int questionNumber;
  final String optionId;
  final int optionNumber;
  final String optionText;
  final String direction;
  final bool saveOption;
  final bool goNext;
  final String reason;
}

class QuizHistoryAttempt {
  const QuizHistoryAttempt({
    required this.id,
    required this.accountId,
    required this.accountLabel,
    required this.examId,
    required this.examTitle,
    required this.courseId,
    required this.courseTitle,
    required this.durationMinutes,
    required this.timeUsedSeconds,
    required this.totalQuestions,
    required this.answeredCount,
    required this.unansweredCount,
    required this.serverMessage,
    required this.completedAtJalali,
    required this.completedAtNum,
    required this.completedAtTime,
    required this.completedAtIso,
    required this.items,
  });

  final String id;
  final String accountId;
  final String accountLabel;
  final int examId;
  final String examTitle;
  final String courseId;
  final String courseTitle;
  final int durationMinutes;
  final int timeUsedSeconds;
  final int totalQuestions;
  final int answeredCount;
  final int unansweredCount;
  final String serverMessage;
  final String completedAtJalali;
  final String completedAtNum;
  final String completedAtTime;
  final String completedAtIso;
  final List<Map<String, dynamic>> items;

  Map<String, dynamic> toJson() => {
        'id': id,
        'account_id': accountId,
        'account_label': accountLabel,
        'exam_id': examId,
        'exam_title': examTitle,
        'course_id': courseId,
        'course_title': courseTitle,
        'duration_minutes': durationMinutes,
        'time_used_seconds': timeUsedSeconds,
        'total_questions': totalQuestions,
        'answered_count': answeredCount,
        'unanswered_count': unansweredCount,
        'server_message': serverMessage,
        'completed_at_jalali': completedAtJalali,
        'completed_at_num': completedAtNum,
        'completed_at_time': completedAtTime,
        'completed_at_iso': completedAtIso,
        'items': items,
      };

  factory QuizHistoryAttempt.fromJson(Map<String, dynamic> d) => QuizHistoryAttempt(
        id: (d['id'] ?? '').toString(),
        accountId: (d['account_id'] ?? '').toString(),
        accountLabel: (d['account_label'] ?? '').toString(),
        examId: (d['exam_id'] as num?)?.toInt() ?? 0,
        examTitle: (d['exam_title'] ?? 'آزمون').toString(),
        courseId: (d['course_id'] ?? '').toString(),
        courseTitle: (d['course_title'] ?? '').toString(),
        durationMinutes: (d['duration_minutes'] as num?)?.toInt() ?? 0,
        timeUsedSeconds: (d['time_used_seconds'] as num?)?.toInt() ?? 0,
        totalQuestions: (d['total_questions'] as num?)?.toInt() ?? 0,
        answeredCount: (d['answered_count'] as num?)?.toInt() ?? 0,
        unansweredCount: (d['unanswered_count'] as num?)?.toInt() ?? 0,
        serverMessage: (d['server_message'] ?? '').toString(),
        completedAtJalali: (d['completed_at_jalali'] ?? '').toString(),
        completedAtNum: (d['completed_at_num'] ?? '').toString(),
        completedAtTime: (d['completed_at_time'] ?? '').toString(),
        completedAtIso: (d['completed_at_iso'] ?? '').toString(),
        items: ((d['items'] as List?) ?? const [])
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList(),
      );
}

// ---------------------------------------------------------------------------
// Bot Reports Models
// ---------------------------------------------------------------------------

class BotSentMessage {
  const BotSentMessage({
    required this.kind, // 'auto_repeat' | 'greeting' | 'manual'
    required this.text,
    required this.podName,
    required this.repeatCount,
    required this.time,
    required this.iso,
  });

  final String kind;
  final String text;
  final String podName;
  final int repeatCount;
  final String time;
  final String iso;

  Map<String, dynamic> toJson() => {
        'kind': kind,
        'text': text,
        'pod_name': podName,
        'repeat_count': repeatCount,
        'time': time,
        'iso': iso,
      };

  factory BotSentMessage.fromJson(Map<String, dynamic> d) => BotSentMessage(
        kind: (d['kind'] ?? 'manual').toString(),
        text: (d['text'] ?? '').toString(),
        podName: (d['pod_name'] ?? '').toString(),
        repeatCount: (d['repeat_count'] as num?)?.toInt() ?? 0,
        time: (d['time'] ?? '').toString(),
        iso: (d['iso'] ?? '').toString(),
      );
}

class BotSessionEvent {
  const BotSessionEvent({required this.time, required this.text});
  final String time;
  final String text;

  Map<String, dynamic> toJson() => {'time': time, 'text': text};

  factory BotSessionEvent.fromJson(Map<String, dynamic> d) => BotSessionEvent(
        time: (d['time'] ?? '').toString(),
        text: (d['text'] ?? '').toString(),
      );
}

class BotReportSession {
  BotReportSession({
    required this.id,
    required this.accountId,
    required this.accountLabel,
    required this.courseTitle,
    required this.roomTitle,
    required this.displayTitle,
    required this.entryMode,
    required this.host,
    required this.adapter,
    required this.localIp,
    required this.userName,
    required this.jalaliFull,
    required this.jalaliNum,
    required this.joinIso,
    required this.joinEpochSec,
    required this.joinTime,
    this.leaveIso = '',
    this.leaveEpochSec,
    this.leaveTime = '',
    this.durationSecs,
    this.leaveReason = '',
    this.status = 'active',
    this.receivedCount = 0,
    this.peakUsers = 0,
    List<BotSentMessage>? sentMessages,
    List<BotSessionEvent>? events,
  })  : sentMessages = sentMessages ?? <BotSentMessage>[],
        events = events ?? <BotSessionEvent>[];

  final String id;
  final String accountId;
  final String accountLabel;
  String courseTitle;
  String roomTitle;
  String displayTitle;
  final String entryMode; // 'auto' | 'manual'
  String host;
  String adapter;
  String localIp;
  String userName;
  final String jalaliFull;
  final String jalaliNum;
  final String joinIso;
  final double joinEpochSec;
  final String joinTime;
  String leaveIso;
  double? leaveEpochSec;
  String leaveTime;
  double? durationSecs;
  String leaveReason;
  String status; // 'active' | 'ended'
  int receivedCount;
  int peakUsers;
  final List<BotSentMessage> sentMessages;
  final List<BotSessionEvent> events;

  Map<String, dynamic> toJson() => {
        'id': id,
        'account_id': accountId,
        'account_label': accountLabel,
        'course_title': courseTitle,
        'room_title': roomTitle,
        'display_title': displayTitle,
        'entry_mode': entryMode,
        'host': host,
        'adapter': adapter,
        'local_ip': localIp,
        'user_name': userName,
        'jalali_full': jalaliFull,
        'jalali_num': jalaliNum,
        'join_iso': joinIso,
        'join_epoch': joinEpochSec,
        'join_time': joinTime,
        'leave_iso': leaveIso,
        'leave_epoch': leaveEpochSec,
        'leave_time': leaveTime,
        'duration_secs': durationSecs,
        'leave_reason': leaveReason,
        'status': status,
        'received_count': receivedCount,
        'peak_users': peakUsers,
        'sent_messages': sentMessages.map((m) => m.toJson()).toList(),
        'events': events.map((e) => e.toJson()).toList(),
      };

  factory BotReportSession.fromJson(Map<String, dynamic> d) => BotReportSession(
        id: (d['id'] ?? '').toString(),
        accountId: (d['account_id'] ?? '').toString(),
        accountLabel: (d['account_label'] ?? '').toString(),
        courseTitle: (d['course_title'] ?? '').toString(),
        roomTitle: (d['room_title'] ?? '').toString(),
        displayTitle: (d['display_title'] ?? 'کلاس').toString(),
        entryMode: (d['entry_mode'] ?? 'manual').toString(),
        host: (d['host'] ?? '').toString(),
        adapter: (d['adapter'] ?? '').toString(),
        localIp: (d['local_ip'] ?? '').toString(),
        userName: (d['user_name'] ?? '').toString(),
        jalaliFull: (d['jalali_full'] ?? '').toString(),
        jalaliNum: (d['jalali_num'] ?? '').toString(),
        joinIso: (d['join_iso'] ?? '').toString(),
        joinEpochSec: (d['join_epoch'] as num?)?.toDouble() ?? 0.0,
        joinTime: (d['join_time'] ?? '').toString(),
        leaveIso: (d['leave_iso'] ?? '').toString(),
        leaveEpochSec: (d['leave_epoch'] as num?)?.toDouble(),
        leaveTime: (d['leave_time'] ?? '').toString(),
        durationSecs: (d['duration_secs'] as num?)?.toDouble(),
        leaveReason: (d['leave_reason'] ?? '').toString(),
        status: (d['status'] ?? 'ended').toString(),
        receivedCount: (d['received_count'] as num?)?.toInt() ?? 0,
        peakUsers: (d['peak_users'] as num?)?.toInt() ?? 0,
        sentMessages: ((d['sent_messages'] as List?) ?? const [])
            .whereType<Map>()
            .map((e) => BotSentMessage.fromJson(Map<String, dynamic>.from(e)))
            .toList(),
        events: ((d['events'] as List?) ?? const [])
            .whereType<Map>()
            .map((e) => BotSessionEvent.fromJson(Map<String, dynamic>.from(e)))
            .toList(),
      );
}

// ---------------------------------------------------------------------------
// Multi-Account & App Settings Models
// ---------------------------------------------------------------------------

class AccountConfig {
  AccountConfig({
    required this.id,
    required this.label,
    this.roomUrl = '',
    this.sessionOverride = '',
    this.unitName = '',
    this.provinceName = '',
    this.termTitle = '',
    this.termUrl = '',
    this.studentId = '',
    this.studentName = '',
    this.rememberPassword = true,
    this.automationEnabled = false,
    this.preJoinMins = 2,
    this.disconnectOnEnd = true,
    this.switchToChat = true,
    this.autoRepeat = true,
    this.repeatCount = 3,
    this.repeatWindow = 60,
    this.repeatCooldown = 120,
    this.repeatDistinctUsers = true,
    this.greetingEnabled = false,
    this.greetingText = 'سلام خسته نباشید',
    List<String>? greetedSessions,
    List<CourseInfo>? cachedCourses,
  })  : greetedSessions = greetedSessions ?? <String>[],
        cachedCourses = cachedCourses ?? <CourseInfo>[];

  final String id;
  String label;
  String roomUrl;
  String sessionOverride;
  String unitName;
  String provinceName;
  String termTitle;
  String termUrl;
  String studentId;
  String studentName;
  bool rememberPassword;
  bool automationEnabled;
  int preJoinMins;
  bool disconnectOnEnd;
  bool switchToChat;
  bool autoRepeat;
  int repeatCount;
  int repeatWindow;
  int repeatCooldown;
  bool repeatDistinctUsers;
  bool greetingEnabled;
  String greetingText;
  final List<String> greetedSessions;
  final List<CourseInfo> cachedCourses;

  Map<String, dynamic> toJson() => {
        'id': id,
        'label': label,
        'room_url': roomUrl,
        'session_override': sessionOverride,
        'unit_name': unitName,
        'province_name': provinceName,
        'term_title': termTitle,
        'term_url': termUrl,
        'student_id': studentId,
        'student_name': studentName,
        'remember_password': rememberPassword,
        'automation_enabled': automationEnabled,
        'pre_join_mins': preJoinMins,
        'disconnect_on_end': disconnectOnEnd,
        'switch_to_chat': switchToChat,
        'auto_repeat': autoRepeat,
        'repeat_count': repeatCount,
        'repeat_window': repeatWindow,
        'repeat_cooldown': repeatCooldown,
        'repeat_distinct_users': repeatDistinctUsers,
        'greeting_enabled': greetingEnabled,
        'greeting_text': greetingText,
        'greeted_sessions': greetedSessions.take(40).toList(),
        'cached_courses': cachedCourses.map((c) => c.toJson()).toList(),
      };

  factory AccountConfig.fromJson(Map<String, dynamic> d) => AccountConfig(
        id: (d['id'] ?? 'acc_1').toString(),
        label: (d['label'] ?? 'اکانت ۱').toString(),
        roomUrl: (d['room_url'] ?? '').toString(),
        sessionOverride: (d['session_override'] ?? '').toString(),
        unitName: (d['unit_name'] ?? '').toString(),
        provinceName: (d['province_name'] ?? '').toString(),
        termTitle: (d['term_title'] ?? '').toString(),
        termUrl: (d['term_url'] ?? '').toString(),
        studentId: (d['student_id'] ?? '').toString(),
        studentName: (d['student_name'] ?? '').toString(),
        rememberPassword: d['remember_password'] != false,
        automationEnabled: d['automation_enabled'] == true,
        preJoinMins: (d['pre_join_mins'] as num?)?.toInt() ?? 2,
        disconnectOnEnd: d['disconnect_on_end'] != false,
        switchToChat: d['switch_to_chat'] != false,
        autoRepeat: d['auto_repeat'] != false,
        repeatCount: (d['repeat_count'] as num?)?.toInt() ?? 3,
        repeatWindow: (d['repeat_window'] as num?)?.toInt() ?? 60,
        repeatCooldown: (d['repeat_cooldown'] as num?)?.toInt() ?? 120,
        repeatDistinctUsers: d['repeat_distinct_users'] != false,
        greetingEnabled: d['greeting_enabled'] == true,
        greetingText: (d['greeting_text'] ?? 'سلام خسته نباشید').toString(),
        greetedSessions: ((d['greeted_sessions'] as List?) ?? const [])
            .map((e) => e.toString())
            .toList(),
        cachedCourses: ((d['cached_courses'] as List?) ?? const [])
            .whereType<Map>()
            .map((e) => CourseInfo.fromJson(Map<String, dynamic>.from(e)))
            .toList(),
      );
}

class AppSettings {
  AppSettings({
    this.isDark = true,
    this.accentTheme = 'yellow', // Default golden yellow matching desktop
    this.fontScale = 1.0,
    this.notificationsEnabled = true,
    this.soundAlert = true,
    this.historyCount = 200,
    this.autoReconnect = true,
    this.bypassVpnForClasses = true,
    this.receiveScreenShare = true,
    this.voiceEnabled = true,
    this.voiceVolume = 1.0,
    this.voiceActiveAccountOnly = true,
    this.geminiModel = 'gemini-live-1',
    this.geminiVoice = 'Fola',
    this.geminiThinkingLevel = 'HIGH',
    this.geminiRequireVpn = true,
    this.geminiProxyUrl = '',
    this.activeAccountId = 'acc_1',
    this.settingsSchemaV = 3,
    List<AccountConfig>? accounts,
  }) : accounts = (accounts != null && accounts.isNotEmpty)
            ? accounts
            : <AccountConfig>[AccountConfig(id: 'acc_1', label: 'اکانت ۱')];

  bool isDark;
  String accentTheme; // 'yellow' | 'green'
  double fontScale;
  bool notificationsEnabled;
  bool soundAlert;
  int historyCount;
  bool autoReconnect;
  bool bypassVpnForClasses;
  bool receiveScreenShare;
  bool voiceEnabled;
  double voiceVolume;
  bool voiceActiveAccountOnly;
  String geminiModel;
  String geminiVoice;
  String geminiThinkingLevel;
  bool geminiRequireVpn;
  String geminiProxyUrl;
  String activeAccountId;
  int settingsSchemaV;
  final List<AccountConfig> accounts;

  Map<String, dynamic> toJson() => {
        'settings_schema_v': settingsSchemaV,
        'is_dark': isDark,
        'accent_theme': accentTheme,
        'font_scale': fontScale,
        'notifications_enabled': notificationsEnabled,
        'sound_alert': soundAlert,
        'history_count': historyCount,
        'auto_reconnect': autoReconnect,
        'bypass_vpn_for_classes': bypassVpnForClasses,
        'receive_screen_share': receiveScreenShare,
        'voice_enabled': voiceEnabled,
        'voice_volume': voiceVolume,
        'voice_active_account_only': voiceActiveAccountOnly,
        'gemini_model': geminiModel,
        'gemini_voice': geminiVoice,
        'gemini_thinking_level': geminiThinkingLevel,
        'gemini_require_vpn': geminiRequireVpn,
        'gemini_proxy_url': geminiProxyUrl,
        'active_account_id': activeAccountId,
        'accounts': accounts.map((a) => a.toJson()).toList(),
      };

  factory AppSettings.fromJson(Map<String, dynamic> d) {
    final accs = ((d['accounts'] as List?) ?? const [])
        .whereType<Map>()
        .map((e) => AccountConfig.fromJson(Map<String, dynamic>.from(e)))
        .toList();
    final prevSchema = (d['settings_schema_v'] as num?)?.toInt() ?? 1;
    var hist = ((d['history_count'] as num?)?.toInt() ?? 200).clamp(0, 500);
    if (prevSchema < 3 && hist == 10) {
      hist = 200;
    }
    return AppSettings(
      isDark: d['is_dark'] != false,
      accentTheme: (d['accent_theme'] ?? 'yellow').toString() == 'green' ? 'green' : 'yellow',
      fontScale: ((d['font_scale'] as num?)?.toDouble() ?? 1.0).clamp(0.85, 1.3),
      notificationsEnabled: d['notifications_enabled'] != false,
      soundAlert: d['sound_alert'] != false,
      historyCount: hist,
      autoReconnect: d['auto_reconnect'] != false,
      bypassVpnForClasses: d['bypass_vpn_for_classes'] != false,
      receiveScreenShare: d['receive_screen_share'] != false,
      voiceEnabled: d['voice_enabled'] != false,
      voiceVolume: ((d['voice_volume'] as num?)?.toDouble() ?? 1.0).clamp(0.0, 1.5),
      voiceActiveAccountOnly: d['voice_active_account_only'] != false,
      geminiModel: (d['gemini_model'] ?? 'gemini-live-1').toString(),
      geminiVoice: (d['gemini_voice'] ?? 'Fola').toString(),
      geminiThinkingLevel: (d['gemini_thinking_level'] ?? 'HIGH').toString().toUpperCase(),
      geminiRequireVpn: d['gemini_require_vpn'] != false,
      geminiProxyUrl: (d['gemini_proxy_url'] ?? '').toString(),
      activeAccountId: (d['active_account_id'] ?? (accs.isNotEmpty ? accs.first.id : 'acc_1')).toString(),
      settingsSchemaV: 3,
      accounts: accs.isNotEmpty ? accs : <AccountConfig>[AccountConfig(id: 'acc_1', label: 'اکانت ۱')],
    );
  }
}

// ---------------------------------------------------------------------------
// Android Platform & Gemini Feed Models
// ---------------------------------------------------------------------------

class AndroidPermissionsStatus {
  const AndroidPermissionsStatus({
    this.batteryOptimizationIgnored = false,
    this.notificationsGranted = false,
    this.exactAlarmGranted = false,
    this.microphoneGranted = false,
    this.foregroundServiceRunning = false,
    this.androidSdkInt = 34,
    this.manufacturer = '',
    this.hasOemAutostartScreen = false,
  });

  final bool batteryOptimizationIgnored;
  final bool notificationsGranted;
  final bool exactAlarmGranted;
  final bool microphoneGranted;
  final bool foregroundServiceRunning;
  final int androidSdkInt;
  final String manufacturer;
  final bool hasOemAutostartScreen;

  int get grantedCount =>
      (batteryOptimizationIgnored ? 1 : 0) +
      (notificationsGranted ? 1 : 0) +
      (exactAlarmGranted ? 1 : 0) +
      (microphoneGranted ? 1 : 0);

  factory AndroidPermissionsStatus.fromMap(Map<dynamic, dynamic> m) =>
      AndroidPermissionsStatus(
        batteryOptimizationIgnored: m['batteryOptimizationIgnored'] == true,
        notificationsGranted: m['notificationsGranted'] == true,
        exactAlarmGranted: m['exactAlarmGranted'] == true,
        microphoneGranted: m['microphoneGranted'] == true,
        foregroundServiceRunning: m['foregroundServiceRunning'] == true,
        androidSdkInt: (m['androidSdkInt'] as num?)?.toInt() ?? 34,
        manufacturer: (m['manufacturer'] ?? '').toString(),
        hasOemAutostartScreen: m['hasOemAutostartScreen'] == true,
      );
}

class NetworkVpnStatus {
  const NetworkVpnStatus({
    this.viaVpn = false,
    this.vpnActive = false,
    this.mode = 'direct',
    this.transport = 'نامشخص',
    this.hasWifi = false,
    this.hasCellular = false,
    this.hasInternet = true,
    this.vpnInterface = '',
    this.systemProxy = '',
    this.detail = 'در حال بررسی شبکه...',
  });

  final bool viaVpn;
  final bool vpnActive;
  final String mode;
  final String transport;
  final bool hasWifi;
  final bool hasCellular;
  final bool hasInternet;
  final String vpnInterface;
  final String systemProxy;
  final String detail;

  factory NetworkVpnStatus.fromMap(Map<dynamic, dynamic> m) => NetworkVpnStatus(
        viaVpn: m['viaVpn'] == true,
        vpnActive: m['vpnActive'] == true,
        mode: (m['mode'] ?? 'direct').toString(),
        transport: (m['transport'] ?? '').toString(),
        hasWifi: m['hasWifi'] == true,
        hasCellular: m['hasCellular'] == true,
        hasInternet: m['hasInternet'] != false,
        vpnInterface: (m['vpnInterface'] ?? '').toString(),
        systemProxy: (m['systemProxy'] ?? '').toString(),
        detail: (m['detail'] ?? '').toString(),
      );
}

class GeminiFeedEntry {
  const GeminiFeedEntry({
    required this.id,
    required this.role, // 'user' | 'model' | 'tool' | 'system' | 'error'
    required this.text,
    required this.timeStr,
  });

  final String id;
  final String role;
  final String text;
  final String timeStr;

  GeminiFeedEntry copyWith({String? text}) => GeminiFeedEntry(
        id: id,
        role: role,
        text: text ?? this.text,
        timeStr: timeStr,
      );
}

class SystemLogEntry {
  const SystemLogEntry({
    required this.timeStr,
    required this.level, // 'info' | 'warn' | 'error' | 'debug'
    required this.text,
    this.accountLabel = '',
  });

  final String timeStr;
  final String level;
  final String text;
  final String accountLabel;
}

// ---------------------------------------------------------------------------
// Shared Class Media (Images, PDF Slides, Whiteboards, Live Screen) & VoIP
// ---------------------------------------------------------------------------

class SharedClassItem {
  const SharedClassItem({
    required this.id,
    required this.podId,
    required this.podName,
    required this.ctId,
    required this.kind, // 'image' | 'file_image' | 'pdf' | 'whiteboard' | 'screen' | 'screen_snapshot'
    required this.title,
    required this.mime,
    required this.imageBytes,
    required this.width,
    required this.height,
    required this.whenStr,
    this.sourceUrl = '',
    this.pageNum = 0,
    this.pageCount = 0,
    this.codec = '',
    this.isLive = false,
    this.seq = 0,
    this.receivedAtMs = 0,
  });

  final String id;
  final String podId;
  final String podName;
  final String ctId;
  final String kind;
  final String title;
  final String mime;
  final Uint8List imageBytes;
  final int width;
  final int height;
  final String whenStr;
  final String sourceUrl;
  final int pageNum;
  final int pageCount;
  final String codec;
  final bool isLive;
  final int seq;
  final int receivedAtMs;

  String get kindLabelFa => switch (kind) {
        'image' => 'تصویر',
        'file_image' => 'فایل تصویری',
        'pdf' => 'سند / اسلاید',
        'screen' => 'صفحه زنده',
        'screen_snapshot' => 'اسنپ‌شات صفحه',
        'whiteboard' => 'وایت‌بورد',
        _ => 'محتوای کلاس',
      };

  SharedClassItem copyWith({
    Uint8List? imageBytes,
    String? mime,
    int? width,
    int? height,
    String? whenStr,
    int? pageNum,
    int? pageCount,
    bool? isLive,
    int? seq,
    int? receivedAtMs,
  }) =>
      SharedClassItem(
        id: id,
        podId: podId,
        podName: podName,
        ctId: ctId,
        kind: kind,
        title: title,
        mime: mime ?? this.mime,
        imageBytes: imageBytes ?? this.imageBytes,
        width: width ?? this.width,
        height: height ?? this.height,
        whenStr: whenStr ?? this.whenStr,
        sourceUrl: sourceUrl,
        pageNum: pageNum ?? this.pageNum,
        pageCount: pageCount ?? this.pageCount,
        codec: codec,
        isLive: isLive ?? this.isLive,
        seq: seq ?? this.seq,
        receivedAtMs: receivedAtMs ?? this.receivedAtMs,
      );
}

List<SharedClassItem> sortSharedClassItems(
  List<SharedClassItem> items, {
  String mode = 'smart',
}) {
  if (items.isEmpty) return const <SharedClassItem>[];
  final indexed = <({int idx, SharedClassItem item})>[
    for (var i = 0; i < items.length; i++) (idx: i, item: items[i]),
  ];
  if (mode == 'newest') {
    indexed.sort((a, b) {
      final sa = a.item.seq > 0 ? a.item.seq : a.idx;
      final sb = b.item.seq > 0 ? b.item.seq : b.idx;
      final c = sb.compareTo(sa);
      return c != 0 ? c : b.idx.compareTo(a.idx);
    });
    return indexed.map((e) => e.item).toList();
  }
  if (mode == 'oldest') {
    indexed.sort((a, b) {
      final sa = a.item.seq > 0 ? a.item.seq : a.idx;
      final sb = b.item.seq > 0 ? b.item.seq : b.idx;
      final c = sa.compareTo(sb);
      return c != 0 ? c : a.idx.compareTo(b.idx);
    });
    return indexed.map((e) => e.item).toList();
  }

  // 'smart': chronological arrival, keeping pages of the same PDF sorted ascending (1, 2, 3...)
  final docFirstSeq = <String, int>{};
  for (final e in indexed) {
    final seq = e.item.seq > 0 ? e.item.seq : e.idx;
    if (e.item.kind == 'pdf' && e.item.ctId.isNotEmpty) {
      final dkey = '${e.item.podId}:${e.item.ctId}';
      final cur = docFirstSeq[dkey];
      if (cur == null || seq < cur) docFirstSeq[dkey] = seq;
    }
  }
  indexed.sort((a, b) {
    final sa = a.item.seq > 0 ? a.item.seq : a.idx;
    final sb = b.item.seq > 0 ? b.item.seq : b.idx;
    final ga = (a.item.kind == 'pdf' && a.item.ctId.isNotEmpty)
        ? (docFirstSeq['${a.item.podId}:${a.item.ctId}'] ?? sa)
        : sa;
    final gb = (b.item.kind == 'pdf' && b.item.ctId.isNotEmpty)
        ? (docFirstSeq['${b.item.podId}:${b.item.ctId}'] ?? sb)
        : sb;
    if (ga != gb) return ga.compareTo(gb);
    final pa = a.item.kind == 'pdf' ? a.item.pageNum : 0;
    final pb = b.item.kind == 'pdf' ? b.item.pageNum : 0;
    if (pa != pb) return pa.compareTo(pb);
    return sa.compareTo(sb);
  });
  return indexed.map((e) => e.item).toList();
}

class SharedMediaStatus {
  const SharedMediaStatus({
    this.podId = '',
    this.podName = '',
    this.ctId = '',
    this.kind = 'none',
    this.status = 'idle', // idle | loading | active | error | unsupported | stopped
    this.title = '',
    this.text = '',
  });

  final String podId;
  final String podName;
  final String ctId;
  final String kind;
  final String status;
  final String title;
  final String text;
}

class VoiceSpeakerInfo {
  const VoiceSpeakerInfo({
    required this.key,
    required this.name,
    this.uid = '',
    this.streamId = '',
    this.isSpeaking = false,
    this.rms = 0.0,
  });

  final String key;
  final String name;
  final String uid;
  final String streamId;
  final bool isSpeaking;
  final double rms;

  VoiceSpeakerInfo copyWith({
    String? name,
    bool? isSpeaking,
    double? rms,
  }) =>
      VoiceSpeakerInfo(
        key: key,
        name: name ?? this.name,
        uid: uid,
        streamId: streamId,
        isSpeaking: isSpeaking ?? this.isSpeaking,
        rms: rms ?? this.rms,
      );
}

class ClassMicState {
  const ClassMicState({
    this.roomUserId = '',
    this.role = 'viewer',
    this.handRaised = false,
    this.voipForParticipants = false,
    this.hasMicRights = false,
    this.micConnecting = false,
    this.micConnected = false,
    this.micPublishing = false,
    this.micMuted = false,
    this.micLevel = 0.0,
  });

  final String roomUserId;
  final String role;
  final bool handRaised;
  final bool voipForParticipants;
  final bool hasMicRights;
  final bool micConnecting;
  final bool micConnected;
  final bool micPublishing;
  final bool micMuted;
  final double micLevel;

  ClassMicState copyWith({
    String? roomUserId,
    String? role,
    bool? handRaised,
    bool? voipForParticipants,
    bool? hasMicRights,
    bool? micConnecting,
    bool? micConnected,
    bool? micPublishing,
    bool? micMuted,
    double? micLevel,
  }) =>
      ClassMicState(
        roomUserId: roomUserId ?? this.roomUserId,
        role: role ?? this.role,
        handRaised: handRaised ?? this.handRaised,
        voipForParticipants: voipForParticipants ?? this.voipForParticipants,
        hasMicRights: hasMicRights ?? this.hasMicRights,
        micConnecting: micConnecting ?? this.micConnecting,
        micConnected: micConnected ?? this.micConnected,
        micPublishing: micPublishing ?? this.micPublishing,
        micMuted: micMuted ?? this.micMuted,
        micLevel: micLevel ?? this.micLevel,
      );
}
