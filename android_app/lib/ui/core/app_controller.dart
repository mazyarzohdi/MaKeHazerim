import 'dart:async';
import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';

import '../../core/utils/persian_utils.dart';
import '../../data/repositories/persistence_repositories.dart';
import '../../data/services/adobe_connect_service.dart';
import '../../data/services/android_platform_service.dart';
import '../../data/services/gemini_live_service.dart';
import '../../data/services/http_cookie_client.dart';
import '../../data/services/quiz_api_service.dart';
import '../../data/services/vadana_service.dart';
import '../../domain/models/app_models.dart';
import '../../domain/services/exam_runner_controller.dart';
import '../../domain/services/schedule_evaluator.dart';

/// Isolated live runtime for a single account so multiple accounts can connect
/// simultaneously to separate classes without cross-talk or message mixing.
class AccountRuntime {
  AccountRuntime({required this.config});

  final AccountConfig config;

  // Live Adobe Connect connection
  AdobeConnectWatcher? watcher;
  String connState = 'disconnected'; // disconnected|connecting|connected|reconnecting|error
  String connStatusText = 'قطع ارتباط';
  String roomTitle = '';
  String connectedUserName = '';
  int onlineUsers = 0;
  int unreadCount = 0;
  final Map<String, String> chatPods = <String, String>{};
  final List<ChatMessage> messages = <ChatMessage>[];
  String? activeReportSessionId;
  String historySessionId = '';
  String lastEntryMode = 'manual';
  bool autoJoinedCurrent = false;
  String activeAutoCourseId = '';
  DateTime? activeAutoEndDt;
  Map<String, dynamic> repeatLiveStatus = <String, dynamic>{};

  // Shared Class Media (PDF slides, images, whiteboards, live screen) & VoIP voice
  final List<SharedClassItem> sharedImages = <SharedClassItem>[];
  int sharedSeq = 0;
  String activeSharedId = '';
  int unreadSharedCount = 0;
  SharedMediaStatus shareStatus = const SharedMediaStatus();
  final List<VoiceSpeakerInfo> voiceSpeakers = <VoiceSpeakerInfo>[];
  ClassMicState micState = const ClassMicState();

  SharedClassItem? get activeSharedItem {
    if (sharedImages.isEmpty) return null;
    if (activeSharedId.isNotEmpty) {
      for (final it in sharedImages) {
        if (it.id == activeSharedId) return it;
      }
    }
    return sharedImages.last;
  }

  List<VoiceSpeakerInfo> get speakingNow =>
      voiceSpeakers.where((s) => s.isSpeaking).toList();

  // Auto-connect countdown timer
  DateTime? timerDeadline;
  int timerHours = 0;
  int timerMinutes = 15;
  int timerSeconds = 0;
  int get timerRemainingSeconds {
    if (timerDeadline == null) return 0;
    final rem = timerDeadline!.difference(DateTime.now()).inSeconds;
    return rem < 0 ? 0 : rem;
  }

  // Vadana client & schedule runtime
  VadanaClient? vadanaClient;
  String cachedPassword = '';
  bool isLoggingInVadana = false;
  bool isRefreshingCourses = false;
  String vadanaError = '';
  bool isJoiningAuto = false;
  DateTime? lastAutoJoinAttempt;
  DateTime? autoJoinNextRetryAt;
  String autoJoinPhase = 'off'; // off|waiting|attempting|not_open|connected|failed
  String autoJoinMessage = '';
  int autoJoinAttempts = 0;
  String autoNotifiedFailKey = '';
  String autoNotifiedWaitKey = '';
  String lastScheduledAlarmKey = '';
  ActiveOccurrence? currentOccurrence;
  ActiveOccurrence? nextOccurrence;

  bool get isConnected => connState == 'connected';
  bool get isBusyConnecting => connState == 'connecting' || connState == 'reconnecting';
  bool get isVadanaLoggedIn =>
      vadanaClient != null ||
      (config.studentId.trim().isNotEmpty &&
          config.termUrl.trim().isNotEmpty &&
          (cachedPassword.isNotEmpty ||
              config.studentName.trim().isNotEmpty ||
              config.cachedCourses.isNotEmpty));
}

/// Master application ViewModel coordinating:
/// - Multi-account live rooms & Vadana auto-join
/// - Iran clock sync & Android Foreground Service + Exact Alarms
/// - ExamRunnerController & Gemini Live real-time voice/text + 24 tools
/// - Android Permissions Hub & Network/VPN inspection
class AppController extends ChangeNotifier {
  AppController({AndroidPlatformService? platform})
      : platform = platform ?? AndroidPlatformService() {
    settingsRepo = SettingsRepository(platform: this.platform);
    reportsRepo = ReportsRepository(platform: this.platform);
    quizHistoryRepo = QuizHistoryRepository(platform: this.platform);
    chatHistoryRepo = ChatHistoryRepository(platform: this.platform);
    examController = ExamRunnerController(
      quizApi: quizApi,
      historyRepo: quizHistoryRepo,
      iranNowGetter: iranClock.nowIran,
      onActionNotice: (msg) {
        _addGeminiFeed('tool', msg);
        addLog('info', msg);
      },
    );
    geminiService = GeminiLiveService(
      onEvent: _onGeminiEvent,
      toolExecutor: _executeGeminiTool,
    );
  }

  final AndroidPlatformService platform;
  late final SettingsRepository settingsRepo;
  late final ReportsRepository reportsRepo;
  late final QuizHistoryRepository quizHistoryRepo;
  late final ChatHistoryRepository chatHistoryRepo;
  final QuizApiService quizApi = QuizApiService();
  final IranClock iranClock = IranClock();
  VadamapService? vadamapService;
  late final ExamRunnerController examController;
  late final GeminiLiveService geminiService;

  AppSettings settings = AppSettings();
  final Map<String, AccountRuntime> runtimes = <String, AccountRuntime>{};
  final List<SystemLogEntry> logs = <SystemLogEntry>[];

  // Navigation: 0=چت, 1=اتصال, 2=اتوماسیون, 3=آزمون‌ها, 4=جمنای, 5=گزارشات, 6=تنظیمات, 7=تصاویر
  int currentTabIndex = 0;
  // Connection sub-tab: 0=ربات پیام خودکار, 1=اتصال دستی و تایمر
  int connectionSubTab = 0;
  // Automation sub-tab: 0=برنامه و دروس, 1=ورود وادانا, 2=اکانت‌ها و لاگ
  int automationSubTab = 0;
  // Settings category: bot|general|network|media|gemini|all
  String settingsCategory = 'bot';

  // Live chat UI filters & Gallery view state
  String chatFilter = 'all'; // all|public|private|presenters|hosts
  String chatSearchQuery = '';
  String gallerySortMode = 'smart'; // smart|newest|oldest
  bool followInstructor = true;

  // Android permissions, VPN status & Direct Bypass probe
  AndroidPermissionsStatus permissions = const AndroidPermissionsStatus();
  NetworkVpnStatus vpnStatus = const NetworkVpnStatus();
  bool bypassProbeBusy = false;
  bool? bypassProbeOk;
  String bypassProbeDetail = '';

  // Gemini Live UI state
  String geminiApiKey = '';
  String geminiState = 'disconnected'; // disconnected|connecting|connected|error
  String geminiStatusText = 'قطع';
  bool micMuted = false;
  bool speakerMuted = false;
  double audioLevel = 0.0;
  final List<GeminiFeedEntry> geminiFeed = <GeminiFeedEntry>[];
  String _streamingUserId = '';
  String _streamingModelId = '';
  StreamSubscription<Uint8List>? _micSub;
  StreamSubscription<({String accountId, Uint8List flvPayload, double rms})>? _classMicSub;
  StreamSubscription<Map<String, dynamic>>? _nativeEventSub;
  String _classMicPublishingAccountId = '';
  DateTime? _lastMicLevelUiAt;

  Timer? _tickTimer;
  bool initialized = false;

  AccountRuntime get activeRuntime =>
      runtimes[settings.activeAccountId] ?? runtimes.values.first;

  List<AccountRuntime> get allRuntimes =>
      settings.accounts.map((a) => runtimes[a.id]!).toList();

  bool get anyAccountConnected => runtimes.values.any((r) => r.isConnected || r.isBusyConnecting);
  bool get anyTimerActive => runtimes.values.any((r) => r.timerDeadline != null);
  bool get anyAutomationEnabled => runtimes.values.any((r) => r.config.automationEnabled);
  bool get hasAnyVadanaLogin => runtimes.values.any((r) => r.isVadanaLoggedIn);

  Future<void> init({bool skipNetworkSync = false, bool startTicker = true}) async {
    if (initialized) return;
    settings = await settingsRepo.load();
    await reportsRepo.load();
    await quizHistoryRepo.load();
    await chatHistoryRepo.load();
    geminiApiKey = await settingsRepo.readGeminiApiKey();

    // Wire transparent Android VPN-bypass resolver for all university/class traffic
    HttpCookieClient.directProxyResolver = () async {
      if (!settings.bypassVpnForClasses) return null;
      final cfg = await platform.getDirectBypassConfig();
      if (cfg.vpnActive && cfg.ready && cfg.port > 0) {
        return '${cfg.host}:${cfg.port}';
      }
      return null;
    };

    final cacheFile = await settingsRepo.vadamapCacheFile();
    vadamapService = VadamapService(cacheFile: cacheFile);

    runtimes.clear();
    for (final acc in settings.accounts) {
      final rt = AccountRuntime(config: acc);
      rt.cachedPassword = await settingsRepo.readAccountPassword(acc.id);
      rt.messages.addAll(chatHistoryRepo.getRecentMessagesForStartup(acc.id));
      rt.autoJoinPhase = acc.automationEnabled ? 'waiting' : 'off';
      runtimes[acc.id] = rt;
    }
    if (!runtimes.containsKey(settings.activeAccountId)) {
      settings.activeAccountId = settings.accounts.first.id;
    }

    await reportsRepo.closeStaleActiveSessions(iranClock.nowIran());
    examController.setActiveAccount(activeRuntime.config.id, activeRuntime.config.label);
    examController.addListener(notifyListeners);

    await refreshPermissionsAndVpn();

    // Evaluate schedules & restore Foreground Service immediately on app startup!
    final nowStartup = iranClock.nowIran();
    for (final rt in runtimes.values) {
      if (rt.config.cachedCourses.isNotEmpty) {
        _evaluateAccountSchedule(rt, nowStartup);
      }
    }
    await _syncForegroundService();

    await platform.configureClassVoice(
      muted: !settings.voiceEnabled,
      volume: settings.voiceVolume,
      activeAccountId: settings.activeAccountId,
      activeAccountOnly: settings.voiceActiveAccountOnly,
    );

    _classMicSub = platform.classMicEncodedStream.listen((ev) {
      final rt = runtimes[ev.accountId];
      if (rt == null || rt.watcher == null) return;
      rt.watcher!.sendMicAudioFlvPayload(ev.flvPayload, rms: ev.rms);
      final now = DateTime.now();
      if (_lastMicLevelUiAt == null || now.difference(_lastMicLevelUiAt!).inMilliseconds >= 140) {
        _lastMicLevelUiAt = now;
        rt.micState = rt.micState.copyWith(micLevel: ev.rms);
        notifyListeners();
      }
    });

    _nativeEventSub = platform.nativeEvents.listen((ev) {
      final evName = ev['event']?.toString() ?? '';
      if (evName == 'exact_alarm_fired') {
        addLog('info', '⏰ آلارم دقیق اندروید فعال شد: ${ev['title'] ?? ''}');
        _tickSecond();
      } else if (evName == 'class_voice_speakers') {
        final aid = (ev['accountId'] ?? '').toString();
        final rt = runtimes[aid];
        if (rt != null) {
          final rawList = ev['speakers'];
          if (rawList is List) {
            _mergeLiveVoiceActivity(rt, rawList);
          }
        }
      }
    });

    if (!skipNetworkSync) {
      // Non-blocking Iran time sync
      unawaited(iranClock.syncNow().then((_) => notifyListeners()));
    }

    if (startTicker) {
      _tickTimer = Timer.periodic(const Duration(seconds: 1), (_) => _tickSecond());
    }
    initialized = true;
    addLog('info', 'برنامه «$appNameFa» نسخه $appVersion آماده است.');
    notifyListeners();
  }

  // ---------------------------------------------------------------------------
  // Navigation, Theme & Logging
  // ---------------------------------------------------------------------------

  void selectTab(int index) {
    if (index < 0 || index > 7) return;
    currentTabIndex = index;
    if (index == 0) {
      activeRuntime.unreadCount = 0;
    } else if (index == 7) {
      activeRuntime.unreadSharedCount = 0;
    }
    if (index == 6 || index == 4) {
      unawaited(refreshPermissionsAndVpn());
    }
    notifyListeners();
  }

  void setConnectionSubTab(int index) {
    if (index < 0 || index > 1) return;
    if (connectionSubTab == index) return;
    connectionSubTab = index;
    notifyListeners();
  }

  void openConnectionTab({int subTab = 0}) {
    connectionSubTab = subTab.clamp(0, 1);
    currentTabIndex = 1;
    notifyListeners();
  }

  void setSettingsCategory(String category) {
    const valid = {'bot', 'general', 'network', 'media', 'gemini', 'all'};
    if (!valid.contains(category) || settingsCategory == category) return;
    settingsCategory = category;
    notifyListeners();
  }

  void openSettingsCategory(String category) {
    const valid = {'bot', 'general', 'network', 'media', 'gemini', 'all'};
    if (valid.contains(category)) {
      settingsCategory = category;
    }
    currentTabIndex = 6;
    unawaited(refreshPermissionsAndVpn());
    notifyListeners();
  }

  void setAutomationSubTab(int index) {
    if (index < 0 || index > 2) return;
    if (automationSubTab == index) return;
    automationSubTab = index;
    notifyListeners();
  }

  /// Navigates directly to the Vadana login view (Automation tab -> ورود وادانا).
  void openVadanaLogin() {
    automationSubTab = 1;
    currentTabIndex = 2;
    notifyListeners();
  }

  void updateAppearance({
    bool? isDark,
    String? accentTheme,
    double? fontScale,
    bool? notificationsEnabled,
    bool? soundAlert,
    int? historyCount,
    bool? autoReconnect,
    bool? bypassVpnForClasses,
  }) {
    if (isDark != null) settings.isDark = isDark;
    if (accentTheme != null && (accentTheme == 'yellow' || accentTheme == 'green')) {
      settings.accentTheme = accentTheme;
    }
    if (fontScale != null) settings.fontScale = fontScale.clamp(0.85, 1.3);
    if (notificationsEnabled != null) settings.notificationsEnabled = notificationsEnabled;
    if (soundAlert != null) settings.soundAlert = soundAlert;
    if (historyCount != null) settings.historyCount = historyCount.clamp(0, 500);
    if (autoReconnect != null) settings.autoReconnect = autoReconnect;
    if (bypassVpnForClasses != null) settings.bypassVpnForClasses = bypassVpnForClasses;
    settingsRepo.save(settings);
    notifyListeners();
  }

  Future<void> probeDirectVpnBypass() async {
    if (bypassProbeBusy) return;
    bypassProbeBusy = true;
    notifyListeners();
    try {
      await refreshPermissionsAndVpn();
      final res = await platform.probeDirectBypass();
      bypassProbeOk = res.ok;
      bypassProbeDetail = res.detail;
      addLog(res.ok ? 'info' : 'warn', 'تست بایپس VPN: ${res.detail}');
    } finally {
      bypassProbeBusy = false;
      notifyListeners();
    }
  }

  Future<void> openAndroidVpnSettings() async {
    await platform.openVpnSettings();
  }

  Future<void> updateGeminiSettings({
    String? apiKey,
    String? model,
    String? voice,
    String? thinkingLevel,
    bool? requireVpn,
    String? proxyUrl,
  }) async {
    if (apiKey != null) {
      geminiApiKey = apiKey.trim();
      await settingsRepo.saveGeminiApiKey(geminiApiKey);
    }
    if (model != null) settings.geminiModel = model;
    if (voice != null) settings.geminiVoice = voice;
    if (thinkingLevel != null) settings.geminiThinkingLevel = thinkingLevel.toUpperCase();
    if (requireVpn != null) settings.geminiRequireVpn = requireVpn;
    if (proxyUrl != null) settings.geminiProxyUrl = proxyUrl.trim();
    await settingsRepo.save(settings);
    notifyListeners();
  }

  void addLog(String level, String text, {String accountLabel = ''}) {
    logs.insert(
      0,
      SystemLogEntry(
        timeStr: formatTimeHms(iranClock.nowIran()),
        level: level,
        text: text,
        accountLabel: accountLabel,
      ),
    );
    if (logs.length > 300) {
      logs.removeRange(300, logs.length);
    }
    notifyListeners();
  }

  void clearLogs() {
    logs.clear();
    notifyListeners();
  }

  // ---------------------------------------------------------------------------
  // Android Permissions Hub & Foreground Service
  // ---------------------------------------------------------------------------

  Future<void> refreshPermissionsAndVpn() async {
    permissions = await platform.getPermissionsStatus();
    vpnStatus = await platform.getNetworkVpnStatus();
    notifyListeners();
  }

  Future<void> requestBatteryExemption() async {
    await platform.requestBatteryOptimization();
    await Future<void>.delayed(const Duration(milliseconds: 500));
    await refreshPermissionsAndVpn();
  }

  Future<void> requestNotificationsPerm() async {
    await platform.requestNotifications();
    await refreshPermissionsAndVpn();
  }

  Future<void> requestExactAlarmPerm() async {
    await platform.requestExactAlarm();
    await Future<void>.delayed(const Duration(milliseconds: 500));
    await refreshPermissionsAndVpn();
  }

  Future<void> requestMicrophonePerm() async {
    await platform.requestMicrophone();
    await refreshPermissionsAndVpn();
  }

  Future<void> openOemAutostart() async {
    await platform.openOemAutostartSettings();
  }

  Future<void> _syncForegroundService() async {
    final anyClassMic = runtimes.values.any((r) => r.micState.micPublishing || r.micState.micConnected);
    final needMic = (geminiState == 'connected' && !micMuted) || anyClassMic;
    final needBg = anyAccountConnected || anyTimerActive || anyAutomationEnabled || needMic;
    await platform.setBootAutomationFlag(anyAutomationEnabled);

    if (!needBg) {
      await platform.stopForegroundService();
      return;
    }

    final activeCount = runtimes.values.where((r) => r.isConnected).length;
    final parts = <String>[];
    if (activeCount > 0) parts.add('${toPersianDigits(activeCount)} کلاس متصل');
    if (anyTimerActive) parts.add('تایمر فعال');
    if (anyAutomationEnabled) {
      final failing = runtimes.values.where((r) => r.autoJoinPhase == 'failed').toList();
      final waiting = runtimes.values.where((r) => r.autoJoinPhase == 'not_open' || r.autoJoinPhase == 'attempting').toList();
      if (failing.isNotEmpty) {
        parts.add('⚠ خطای ورود خودکار');
      } else if (waiting.isNotEmpty) {
        parts.add('⚡ ${waiting.first.autoJoinMessage.isNotEmpty ? waiting.first.autoJoinMessage : 'در حال ورود خودکار'}');
      } else {
        parts.add('اتوماسیون وادانا');
      }
    }
    if (needMic) parts.add('Gemini Live');

    await platform.startForegroundService(
      title: '$appNameFa — سرویس پس‌زمینه فعال',
      text: parts.join(' • '),
      withMic: needMic,
    );
  }

  // ---------------------------------------------------------------------------
  // Multi-Account Management
  // ---------------------------------------------------------------------------

  void switchAccount(String accountId) {
    if (!runtimes.containsKey(accountId)) return;
    settings.activeAccountId = accountId;
    activeRuntime.unreadCount = 0;
    if (currentTabIndex == 7) {
      activeRuntime.unreadSharedCount = 0;
    }
    examController.setActiveAccount(activeRuntime.config.id, activeRuntime.config.label);
    unawaited(platform.configureClassVoice(activeAccountId: accountId));
    settingsRepo.save(settings);
    notifyListeners();
  }

  Future<AccountRuntime> addAccount(String label) async {
    final nextNum = settings.accounts.length + 1;
    final cleanLabel = label.trim().isEmpty ? 'اکانت ${toPersianDigits(nextNum)}' : label.trim();
    final id = 'acc_${DateTime.now().millisecondsSinceEpoch.toRadixString(36)}';
    final cfg = AccountConfig(id: id, label: cleanLabel);
    settings.accounts.add(cfg);
    final rt = AccountRuntime(config: cfg);
    runtimes[id] = rt;
    settings.activeAccountId = id;
    examController.setActiveAccount(cfg.id, cfg.label);
    await settingsRepo.save(settings);
    addLog('info', 'اکانت جدید «$cleanLabel» اضافه شد.');
    notifyListeners();
    return rt;
  }

  Future<void> renameAccount(String accountId, String newLabel) async {
    final rt = runtimes[accountId];
    if (rt == null || newLabel.trim().isEmpty) return;
    rt.config.label = newLabel.trim();
    if (settings.activeAccountId == accountId) {
      examController.setActiveAccount(rt.config.id, rt.config.label);
    }
    await settingsRepo.save(settings);
    notifyListeners();
  }

  Future<bool> removeAccount(String accountId) async {
    final rt = runtimes[accountId];
    if (rt == null) return false;
    final deletedLabel = rt.config.label;
    await disconnectAccount(accountId, reason: 'حذف اکانت');
    cancelTimer(accountId);
    examController.removeAccount(accountId);
    await settingsRepo.deleteAccountPassword(accountId);
    await chatHistoryRepo.clearAccountHistory(accountId);

    if (settings.accounts.length <= 1) {
      // Sole remaining account: replace with a brand-new empty default account
      runtimes.remove(accountId);
      settings.accounts.clear();
      final freshCfg = AccountConfig(id: 'acc_1', label: 'اکانت ۱');
      settings.accounts.add(freshCfg);
      runtimes[freshCfg.id] = AccountRuntime(config: freshCfg);
      settings.activeAccountId = freshCfg.id;
      examController.setActiveAccount(freshCfg.id, freshCfg.label);
      addLog('warn', 'اکانت «$deletedLabel» حذف و بازنشانی شد.');
    } else {
      runtimes.remove(accountId);
      settings.accounts.removeWhere((a) => a.id == accountId);
      if (settings.activeAccountId == accountId) {
        settings.activeAccountId = settings.accounts.first.id;
        examController.setActiveAccount(activeRuntime.config.id, activeRuntime.config.label);
      }
      addLog('warn', 'اکانت «$deletedLabel» حذف شد.');
    }
    await settingsRepo.save(settings);
    await _syncForegroundService();
    notifyListeners();
    return true;
  }

  AccountRuntime? resolveAccount(String? query) {
    if (query == null || query.trim().isEmpty) return activeRuntime;
    final q = query.trim().toLowerCase();
    for (final rt in allRuntimes) {
      if (rt.config.id.toLowerCase() == q ||
          rt.config.label.toLowerCase() == q ||
          rt.config.studentName.toLowerCase().contains(q)) {
        return rt;
      }
    }
    return null;
  }

  // ---------------------------------------------------------------------------
  // Live Room Connection, Timer, Auto-Repeat & One-Time Greeting
  // ---------------------------------------------------------------------------

  void updateAccountRoomConfig(
    String accountId, {
    String? roomUrl,
    String? sessionOverride,
    bool? autoRepeat,
    int? repeatCount,
    int? repeatWindow,
    int? repeatCooldown,
    bool? repeatDistinctUsers,
    bool? greetingEnabled,
    String? greetingText,
  }) {
    final rt = runtimes[accountId];
    if (rt == null) return;
    final c = rt.config;
    if (roomUrl != null) c.roomUrl = roomUrl.trim();
    if (sessionOverride != null) c.sessionOverride = sessionOverride.trim();
    if (autoRepeat != null) c.autoRepeat = autoRepeat;
    if (repeatCount != null) c.repeatCount = repeatCount.clamp(2, 20);
    if (repeatWindow != null) c.repeatWindow = repeatWindow.clamp(5, 600);
    if (repeatCooldown != null) c.repeatCooldown = repeatCooldown.clamp(0, 600);
    if (repeatDistinctUsers != null) c.repeatDistinctUsers = repeatDistinctUsers;
    if (greetingEnabled != null) c.greetingEnabled = greetingEnabled;
    if (greetingText != null) c.greetingText = greetingText.trim();

    rt.watcher?.configureAutoRepeat(
      enabled: c.autoRepeat,
      threshold: c.repeatCount,
      windowSeconds: c.repeatWindow.toDouble(),
      cooldownSeconds: c.repeatCooldown.toDouble(),
      distinctUsers: c.repeatDistinctUsers,
    );
    rt.watcher?.configureGreeting(c.greetingEnabled, c.greetingText);

    settingsRepo.save(settings);
    notifyListeners();
  }

  void resetAccountGreeting(String accountId) {
    final rt = runtimes[accountId];
    if (rt == null) return;
    rt.watcher?.resetGreetingSent();
    addLog(
      'info',
      'سابقه پیام ورود این جلسه برای «${rt.config.label}» بازنشانی شد.',
      accountLabel: rt.config.label,
    );
    notifyListeners();
  }

  Future<String?> connectAccount(
    String accountId, {
    String? overrideUrl,
    String entryMode = 'manual',
    String courseTitle = '',
  }) async {
    final rt = runtimes[accountId];
    if (rt == null) return 'اکانت یافت نشد.';
    final rawUrl = (overrideUrl ?? rt.config.roomUrl).trim();
    if (rawUrl.isEmpty) return 'آدرس اتاق ادوبی کانکت را وارد کنید.';

    ({String host, String path, String session}) parsed;
    try {
      parsed = parseAdobeRoomUrl(
        rawUrl,
        overrideSession: rt.config.sessionOverride.isEmpty ? null : rt.config.sessionOverride,
      );
    } catch (e) {
      return '$e';
    }

    await disconnectAccount(accountId, reason: 'اتصال مجدد');
    cancelTimer(accountId);

    rt.config.roomUrl = rawUrl;
    rt.roomTitle = courseTitle.isNotEmpty ? courseTitle : parsed.host;
    rt.onlineUsers = 0;
    rt.chatPods.clear();
    rt.lastEntryMode = entryMode;
    rt.repeatLiveStatus = <String, dynamic>{};
    rt.historySessionId = chatHistoryRepo.startOrResumeSession(
      accountId,
      roomTitle: rt.roomTitle,
      courseTitle: courseTitle,
      host: parsed.host,
      iranNow: iranClock.nowIran(),
    );

    final sessionHash = makeSessionHash(parsed.host, parsed.path, parsed.session);
    final alreadyGreeted = rt.config.greetedSessions.contains(sessionHash);

    final reportSession = reportsRepo.startSession(
      entryMode: entryMode,
      iranNow: iranClock.nowIran(),
      roomTitle: rt.roomTitle,
      courseTitle: courseTitle,
      host: parsed.host,
      adapter: vpnStatus.transport.isNotEmpty ? vpnStatus.transport : 'اندروید',
      accountId: rt.config.id,
      accountLabel: rt.config.label,
    );
    rt.activeReportSessionId = reportSession.id;

    final watcher = AdobeConnectWatcher(
      accountId: accountId,
      host: parsed.host,
      path: parsed.path,
      session: parsed.session,
      platform: platform,
      historyCount: settings.historyCount,
      autoReconnect: settings.autoReconnect,
      autoRepeat: rt.config.autoRepeat,
      repeatCount: rt.config.repeatCount,
      repeatWindow: rt.config.repeatWindow.toDouble(),
      repeatCooldown: rt.config.repeatCooldown.toDouble(),
      repeatDistinctUsers: rt.config.repeatDistinctUsers,
      greetingEnabled: rt.config.greetingEnabled,
      greetingText: rt.config.greetingText,
      greetingAlreadySent: alreadyGreeted,
      receiveSharedMedia: true,
      receiveScreenShare: settings.receiveScreenShare,
      receiveVoice: settings.voiceEnabled,
      onEvent: (ev, payload) => _onAdobeEvent(accountId, ev, payload),
    );
    rt.shareStatus = const SharedMediaStatus();
    rt.voiceSpeakers.clear();
    rt.watcher = watcher;
    rt.connState = 'connecting';
    rt.connStatusText = 'در حال اتصال...';
    notifyListeners();

    unawaited(_syncForegroundService());
    unawaited(watcher.runForever());
    settingsRepo.save(settings);
    return null;
  }

  Future<void> disconnectAccount(String accountId, {String reason = 'قطع دستی توسط کاربر'}) async {
    final rt = runtimes[accountId];
    if (rt == null) return;
    final w = rt.watcher;
    rt.watcher = null;
    if (w != null) {
      await w.stop();
    }
    if (rt.activeReportSessionId != null) {
      reportsRepo.endSession(rt.activeReportSessionId!, iranClock.nowIran(), reason: reason);
      rt.activeReportSessionId = null;
    }
    rt.connState = 'disconnected';
    rt.connStatusText = 'قطع ارتباط';
    rt.autoJoinedCurrent = false;
    rt.activeAutoCourseId = '';
    rt.activeAutoEndDt = null;
    rt.voiceSpeakers.clear();
    rt.micState = const ClassMicState();
    rt.shareStatus = const SharedMediaStatus();
    if (_classMicPublishingAccountId == accountId) {
      _classMicPublishingAccountId = '';
      await platform.stopClassMicPublish();
    }
    await platform.clearClassVoiceAccount(accountId);
    await _syncForegroundService();
    notifyListeners();
  }

  void _onAdobeEvent(String accountId, String ev, Map<String, dynamic> payload) {
    final rt = runtimes[accountId];
    if (rt == null) return;
    final repId = rt.activeReportSessionId;

    switch (ev) {
      case 'status':
        rt.connState = (payload['state'] ?? 'disconnected').toString();
        rt.connStatusText = (payload['text'] ?? '').toString();
        if (rt.connState == 'connected' && rt.autoJoinedCurrent) {
          rt.autoJoinPhase = 'connected';
          rt.autoJoinMessage = 'متصل به کلاس «${rt.roomTitle}»';
          rt.autoJoinAttempts = 0;
          rt.autoNotifiedFailKey = '';
        } else if (rt.connState == 'error' && rt.lastEntryMode == 'auto' && rt.config.automationEnabled) {
          rt.autoJoinPhase = 'failed';
          rt.autoJoinMessage = 'اتصال اتاق ناموفق بود: ${rt.connStatusText}';
          rt.activeAutoCourseId = '';
          rt.autoJoinedCurrent = false;
          final fkey = 'ws_err|${rt.roomTitle}|${rt.connStatusText}';
          if (settings.notificationsEnabled && rt.autoNotifiedFailKey != fkey) {
            rt.autoNotifiedFailKey = fkey;
            unawaited(platform.showNotification(
              id: 6300 + accountId.hashCode.abs() % 50,
              title: '❌ ورود خودکار ناموفق (${rt.config.label})',
              body: rt.autoJoinMessage,
            ));
          }
        }
        if (repId != null && rt.connState == 'connected') {
          reportsRepo.recordEvent(repId, 'ورود موفق به چت اتاق', iranClock.nowIran());
        }
        unawaited(_syncForegroundService());
      case 'room_info':
        final title = (payload['room_title'] ?? '').toString();
        final uname = (payload['user_name'] ?? '').toString();
        if (title.isNotEmpty) {
          rt.roomTitle = title;
          if (rt.historySessionId.isNotEmpty) {
            chatHistoryRepo.updateSessionTitle(accountId, rt.historySessionId, title);
          }
        }
        if (uname.isNotEmpty) rt.connectedUserName = uname;
        if (repId != null) {
          reportsRepo.updateMeta(repId, roomTitle: title, userName: uname);
        }
      case 'repeat_status':
        rt.repeatLiveStatus = Map<String, dynamic>.from(payload);
      case 'pod_found':
        final pid = (payload['pod_id'] ?? '').toString();
        final pname = (payload['pod_name'] ?? '').toString();
        if (pid.isNotEmpty) rt.chatPods[pid] = pname;
      case 'user_count':
        final c = (payload['count'] as num?)?.toInt() ?? 0;
        rt.onlineUsers = c;
        if (repId != null) {
          reportsRepo.updateMeta(repId, peakUsers: c, persist: false);
        }
      case 'message':
        final msg = payload['chat_message'];
        if (msg is ChatMessage) {
          rt.messages.add(msg);
          if (rt.messages.length > 500) {
            rt.messages.removeRange(0, rt.messages.length - 500);
          }
          if (rt.historySessionId.isNotEmpty) {
            chatHistoryRepo.appendMessage(accountId, rt.historySessionId, msg);
          }
          if (!msg.isHistory) {
            if (repId != null) {
              reportsRepo.updateMeta(repId, receivedDelta: 1, persist: false);
            }
            if (settings.activeAccountId != accountId || currentTabIndex != 0) {
              rt.unreadCount += 1;
            }
            if (!msg.isMe && settings.soundAlert) {
              unawaited(platform.playNotificationTone());
            }
          }
        }
      case 'auto_sent':
        final text = (payload['text'] ?? '').toString();
        final podName = (payload['pod_name'] ?? '').toString();
        final cnt = (payload['count'] as num?)?.toInt() ?? 0;
        final botMsg = ChatMessage(
          id: 'bot_auto_${DateTime.now().microsecondsSinceEpoch}',
          podId: (payload['pod_id'] ?? '').toString(),
          podName: podName,
          whenStr: formatTimeHms(iranClock.nowIran()),
          sender: 'ربات تکرار خودکار',
          fromPid: 'bot',
          recipient: '',
          type: 4,
          label: 'ربات تکرار',
          text: 'ارسال شد: $text',
          isHistory: false,
          isMe: false,
          isAutoBot: true,
        );
        rt.messages.add(botMsg);
        if (rt.historySessionId.isNotEmpty) {
          chatHistoryRepo.appendMessage(accountId, rt.historySessionId, botMsg);
        }
        if (repId != null) {
          reportsRepo.recordMessage(
            sessionId: repId,
            kind: 'auto_repeat',
            text: text,
            podName: podName,
            repeatCount: cnt,
            iranNow: iranClock.nowIran(),
          );
        }
        if (settings.notificationsEnabled) {
          unawaited(platform.showNotification(
            id: 6100 + accountId.hashCode.abs() % 50,
            title: '🤖 ارسال خودکار ربات (${rt.config.label})',
            body: text,
          ));
        }
      case 'greeting_sent':
        final hash = (payload['session_hash'] ?? '').toString();
        final text = (payload['text'] ?? '').toString();
        final podName = (payload['pod_name'] ?? '').toString();
        final greetMsg = ChatMessage(
          id: 'bot_greet_${DateTime.now().microsecondsSinceEpoch}',
          podId: (payload['pod_id'] ?? '').toString(),
          podName: podName,
          whenStr: formatTimeHms(iranClock.nowIran()),
          sender: 'پیام ورود خودکار',
          fromPid: 'bot',
          recipient: '',
          type: 4,
          label: 'پیام ورود',
          text: 'ارسال شد: $text',
          isHistory: false,
          isMe: false,
          isAutoBot: true,
        );
        rt.messages.add(greetMsg);
        if (rt.historySessionId.isNotEmpty) {
          chatHistoryRepo.appendMessage(accountId, rt.historySessionId, greetMsg);
        }
        if (hash.isNotEmpty && !rt.config.greetedSessions.contains(hash)) {
          rt.config.greetedSessions.insert(0, hash);
          if (rt.config.greetedSessions.length > 40) {
            rt.config.greetedSessions.removeRange(40, rt.config.greetedSessions.length);
          }
          settingsRepo.save(settings);
        }
        if (repId != null) {
          reportsRepo.recordMessage(
            sessionId: repId,
            kind: 'greeting',
            text: text,
            podName: podName,
            iranNow: iranClock.nowIran(),
          );
        }
      case 'clear_history':
        rt.messages.clear();
      case 'shared_state':
        final st = payload['status'];
        if (st is SharedMediaStatus) {
          if (st.status != 'stopped' ||
              rt.shareStatus.status != 'loading' && rt.shareStatus.status != 'error') {
            rt.shareStatus = st;
          }
        }
      case 'shared_file':
        final fname = (payload['name'] ?? '').toString().trim();
        if (fname.isNotEmpty) {
          addLog('info', '📎 فایل اشتراکی در کلاس: $fname', accountLabel: rt.config.label);
        }
      case 'shared_image':
        final item = payload['item'];
        if (item is SharedClassItem) {
          _ingestSharedImage(rt, item, isActiveView: settings.activeAccountId == accountId);
        }
      case 'shared_frame':
        final item = payload['item'];
        if (item is SharedClassItem) {
          _ingestSharedFrame(rt, item);
        }
      case 'voice_speakers':
        final rawList = payload['speakers'];
        if (rawList is List<VoiceSpeakerInfo>) {
          final prevLevels = <String, ({bool speaking, double rms})>{
            for (final s in rt.voiceSpeakers) s.key: (speaking: s.isSpeaking, rms: s.rms),
          };
          rt.voiceSpeakers
            ..clear()
            ..addAll(rawList.map((sp) {
              final prev = prevLevels[sp.key];
              return prev != null
                  ? sp.copyWith(isSpeaking: sp.isSpeaking || prev.speaking, rms: prev.rms)
                  : sp;
            }));
        }
      case 'mic_state':
        final ms = payload['mic_state'];
        if (ms is ClassMicState) {
          final prevLevel = ms.micPublishing && !ms.micMuted ? rt.micState.micLevel : 0.0;
          rt.micState = ms.copyWith(micLevel: prevLevel);
          if (ms.micPublishing) {
            if (_classMicPublishingAccountId != accountId) {
              _classMicPublishingAccountId = accountId;
              unawaited(_startNativeClassMic(accountId, muted: ms.micMuted));
            } else {
              unawaited(platform.setClassMicMuted(ms.micMuted));
            }
          } else if (_classMicPublishingAccountId == accountId) {
            _classMicPublishingAccountId = '';
            unawaited(platform.stopClassMicPublish());
          }
          if (payload['rights_just_granted'] == true && settings.notificationsEnabled) {
            unawaited(platform.showNotification(
              id: 6300 + accountId.hashCode.abs() % 50,
              title: '🎙 دسترسی میکروفون فعال شد (${rt.config.label})',
              body: 'میزبان اجازه صحبت داد؛ اکنون می‌توانید میکروفون خود را وصل کنید.',
            ));
          }
          unawaited(_syncForegroundService());
        }
      case 'log':
        addLog(
          (payload['level'] ?? 'info').toString(),
          (payload['text'] ?? '').toString(),
          accountLabel: rt.config.label,
        );
    }
    notifyListeners();
  }

  // ---------------------------------------------------------------------------
  // Shared Class Media & Live VoIP Controls
  // ---------------------------------------------------------------------------

  void _ingestSharedImage(
    AccountRuntime rt,
    SharedClassItem item, {
    required bool isActiveView,
  }) {
    if (item.imageBytes.isEmpty) return;
    final nowMs = DateTime.now().millisecondsSinceEpoch;
    var replaced = false;
    var stored = item;
    for (var i = 0; i < rt.sharedImages.length; i++) {
      if (rt.sharedImages[i].id == item.id) {
        final prev = rt.sharedImages[i];
        stored = item.copyWith(
          seq: prev.seq > 0 ? prev.seq : (i + 1),
          receivedAtMs: prev.receivedAtMs > 0 ? prev.receivedAtMs : nowMs,
        );
        rt.sharedImages[i] = stored;
        replaced = true;
        break;
      }
    }
    if (!replaced) {
      rt.sharedSeq += 1;
      stored = item.copyWith(seq: rt.sharedSeq, receivedAtMs: nowMs);
      rt.sharedImages.add(stored);
      if (rt.sharedImages.length > 60) {
        rt.sharedImages.removeRange(0, rt.sharedImages.length - 60);
      }
    }
    if (followInstructor || rt.activeSharedId.isEmpty) {
      rt.activeSharedId = stored.id;
    }
    rt.shareStatus = SharedMediaStatus(
      podId: stored.podId,
      podName: stored.podName,
      ctId: stored.ctId,
      kind: stored.kind,
      status: 'active',
      title: stored.title,
      text: stored.title,
    );
    if (!replaced && (!isActiveView || currentTabIndex != 7)) {
      rt.unreadSharedCount += 1;
      if (settings.notificationsEnabled) {
        unawaited(platform.showNotification(
          id: 6200 + rt.config.id.hashCode.abs() % 50,
          title: '🖼 تصویر جدید در کلاس (${rt.config.label})',
          body: stored.title,
        ));
      }
    }
  }

  void _ingestSharedFrame(AccountRuntime rt, SharedClassItem item) {
    if (item.imageBytes.isEmpty) return;
    for (var i = 0; i < rt.sharedImages.length; i++) {
      if (rt.sharedImages[i].id == item.id) {
        final prev = rt.sharedImages[i];
        rt.sharedImages[i] = item.copyWith(
          seq: prev.seq > 0 ? prev.seq : (i + 1),
          receivedAtMs: prev.receivedAtMs > 0 ? prev.receivedAtMs : DateTime.now().millisecondsSinceEpoch,
        );
        return;
      }
    }
    _ingestSharedImage(rt, item, isActiveView: settings.activeAccountId == rt.config.id);
  }

  void _mergeLiveVoiceActivity(AccountRuntime rt, List<dynamic> rawSpeakers) {
    final liveMap = <String, ({String name, bool speaking, double rms})>{};
    for (final e in rawSpeakers) {
      if (e is! Map) continue;
      final key = (e['key'] ?? '').toString();
      if (key.isEmpty) continue;
      liveMap[key] = (
        name: (e['name'] ?? 'سخنران').toString(),
        speaking: e['speaking'] == true,
        rms: (e['rms'] as num?)?.toDouble() ?? 0.0,
      );
    }
    final updated = <VoiceSpeakerInfo>[];
    final seen = <String>{};
    for (final sp in rt.voiceSpeakers) {
      seen.add(sp.key);
      final live = liveMap[sp.key];
      if (live != null) {
        updated.add(sp.copyWith(
          name: live.name.isNotEmpty ? live.name : sp.name,
          isSpeaking: live.speaking,
          rms: live.rms,
        ));
      } else {
        updated.add(sp.copyWith(isSpeaking: false, rms: 0.0));
      }
    }
    for (final entry in liveMap.entries) {
      if (seen.contains(entry.key)) continue;
      updated.add(VoiceSpeakerInfo(
        key: entry.key,
        name: entry.value.name,
        isSpeaking: entry.value.speaking,
        rms: entry.value.rms,
      ));
    }
    rt.voiceSpeakers
      ..clear()
      ..addAll(updated);
    notifyListeners();
  }

  List<SharedClassItem> sortedActiveSharedItems() =>
      sortSharedClassItems(activeRuntime.sharedImages, mode: gallerySortMode);

  int activeSharedSortedIndex() {
    final sorted = sortedActiveSharedItems();
    if (sorted.isEmpty) return -1;
    final aid = activeRuntime.activeSharedId;
    if (aid.isNotEmpty) {
      final idx = sorted.indexWhere((it) => it.id == aid);
      if (idx >= 0) return idx;
    }
    return sorted.length - 1;
  }

  void selectSharedItem(String itemId, {bool userTriggered = true}) {
    final rt = activeRuntime;
    rt.activeSharedId = itemId;
    if (userTriggered &&
        rt.sharedImages.isNotEmpty &&
        itemId != rt.sharedImages.last.id &&
        followInstructor) {
      followInstructor = false;
    }
    notifyListeners();
  }

  void stepGallery(int delta) {
    final sorted = sortedActiveSharedItems();
    if (sorted.length <= 1) return;
    final cur = activeSharedSortedIndex();
    final nxt = (cur + delta).clamp(0, sorted.length - 1);
    if (nxt == cur) return;
    selectSharedItem(sorted[nxt].id, userTriggered: true);
  }

  void cycleGallerySortMode() {
    const order = <String>['smart', 'newest', 'oldest'];
    final idx = order.indexOf(gallerySortMode);
    gallerySortMode = order[(idx + 1) % order.length];
    notifyListeners();
  }

  void setFollowInstructor(bool enabled) {
    followInstructor = enabled;
    if (enabled && activeRuntime.sharedImages.isNotEmpty) {
      activeRuntime.activeSharedId = activeRuntime.sharedImages.last.id;
    }
    notifyListeners();
  }

  void jumpToLatestSharedItem() {
    followInstructor = true;
    if (activeRuntime.sharedImages.isNotEmpty) {
      activeRuntime.activeSharedId = activeRuntime.sharedImages.last.id;
    }
    notifyListeners();
  }

  void refreshActiveSharedContent() {
    final rt = activeRuntime;
    if (rt.watcher != null && rt.isConnected) {
      rt.watcher!.refreshSharedContent();
      addLog('info', 'درخواست تازه‌سازی تصاویر/اسلایدهای کلاس ارسال شد.', accountLabel: rt.config.label);
    } else {
      addLog('warn', 'برای تازه‌سازی تصویر ابتدا باید به کلاس متصل باشید.', accountLabel: rt.config.label);
    }
  }

  Future<void> requestActivePdfPage(String ctId, int page1Based) async {
    await activeRuntime.watcher?.requestPdfPage(ctId, page1Based);
  }

  void captureLiveScreenSnapshot() {
    final rt = activeRuntime;
    final cur = rt.activeSharedItem;
    if (cur == null || cur.imageBytes.isEmpty) return;
    final nowStr = formatTimeHms(iranClock.nowIran());
    rt.sharedSeq += 1;
    final snap = SharedClassItem(
      id: 'snap_${DateTime.now().millisecondsSinceEpoch}',
      podId: cur.podId,
      podName: 'اسنپ‌شات صفحه زنده',
      ctId: cur.ctId,
      kind: 'screen_snapshot',
      title: 'اسنپ‌شات صفحه ($nowStr)',
      mime: cur.mime,
      imageBytes: Uint8List.fromList(cur.imageBytes),
      width: cur.width,
      height: cur.height,
      whenStr: nowStr,
      isLive: false,
      seq: rt.sharedSeq,
      receivedAtMs: DateTime.now().millisecondsSinceEpoch,
    );
    rt.sharedImages.add(snap);
    rt.activeSharedId = snap.id;
    addLog('info', '📸 اسنپ‌شات صفحه نمایش در گالری ثبت شد.', accountLabel: rt.config.label);
    notifyListeners();
  }

  void clearActiveSharedImages() {
    final rt = activeRuntime;
    rt.sharedImages.clear();
    rt.activeSharedId = '';
    rt.unreadSharedCount = 0;
    notifyListeners();
  }

  void setReceiveScreenShare(bool enabled) {
    settings.receiveScreenShare = enabled;
    for (final rt in runtimes.values) {
      rt.watcher?.setReceiveScreenShare(enabled);
    }
    settingsRepo.save(settings);
    addLog('info', enabled ? 'دریافت اشتراک صفحه زنده فعال شد.' : 'دریافت اشتراک صفحه زنده غیرفعال شد.');
    notifyListeners();
  }

  void setClassVoiceEnabled(bool enabled) {
    settings.voiceEnabled = enabled;
    unawaited(platform.configureClassVoice(muted: !enabled));
    for (final rt in runtimes.values) {
      rt.watcher?.setReceiveVoice(enabled);
    }
    settingsRepo.save(settings);
    addLog('info', enabled ? '🔊 صدای زنده کلاس فعال شد.' : '🔇 صدای زنده کلاس بی‌صدا شد.');
    notifyListeners();
  }

  void setClassVoiceVolume(double volume) {
    settings.voiceVolume = volume.clamp(0.0, 1.5);
    unawaited(platform.configureClassVoice(volume: settings.voiceVolume));
    settingsRepo.save(settings);
    notifyListeners();
  }

  void setClassVoiceActiveOnly(bool activeOnly) {
    settings.voiceActiveAccountOnly = activeOnly;
    unawaited(platform.configureClassVoice(
      activeAccountId: settings.activeAccountId,
      activeAccountOnly: activeOnly,
    ));
    settingsRepo.save(settings);
    notifyListeners();
  }

  Future<void> _startNativeClassMic(String accountId, {bool muted = false}) async {
    final res = await platform.startClassMicPublish(accountId: accountId, muted: muted);
    if (!res.ok) {
      _classMicPublishingAccountId = '';
      final rt = runtimes[accountId];
      addLog('error', res.error, accountLabel: rt?.config.label ?? '');
      rt?.watcher?.disconnectMyMic();
      notifyListeners();
    }
  }

  bool toggleHandRaised([String? accountId]) {
    final rt = accountId != null ? runtimes[accountId] : activeRuntime;
    if (rt == null || !rt.isConnected || rt.watcher == null) return false;
    final next = !rt.micState.handRaised;
    return rt.watcher!.setHandRaised(next);
  }

  Future<String?> connectClassMic([String? accountId]) async {
    final rt = accountId != null ? runtimes[accountId] : activeRuntime;
    if (rt == null || !rt.isConnected || rt.watcher == null) {
      return 'ابتدا به کلاس متصل شوید.';
    }
    if (!rt.micState.hasMicRights) {
      return 'هنوز دسترسی میکروفون ندارید. ابتدا روی «اجازه صحبت» بزنید تا میزبان مجوز دهد.';
    }
    if (!permissions.microphoneGranted) {
      final granted = await platform.requestMicrophone();
      await refreshPermissionsAndVpn();
      if (!granted && !permissions.microphoneGranted) {
        return 'برای صحبت کردن، مجوز میکروفون اندروید لازم است.';
      }
    }
    // Disconnect mic on any other account first (single hardware microphone)
    for (final other in runtimes.values) {
      if (other.config.id != rt.config.id && other.micState.micConnected) {
        other.watcher?.disconnectMyMic();
      }
    }
    return rt.watcher!.connectMyMic();
  }

  bool toggleClassMicMute([String? accountId]) {
    final rt = accountId != null ? runtimes[accountId] : activeRuntime;
    if (rt == null || !rt.isConnected || rt.watcher == null) return false;
    if (!rt.micState.micConnected) return false;
    final nextMuted = !rt.micState.micMuted;
    final ok = rt.watcher!.setMyMicMuted(nextMuted);
    if (ok) {
      unawaited(platform.setClassMicMuted(nextMuted));
    }
    return ok;
  }

  Future<void> disconnectClassMic([String? accountId]) async {
    final rt = accountId != null ? runtimes[accountId] : activeRuntime;
    if (rt == null) return;
    rt.watcher?.disconnectMyMic();
    if (_classMicPublishingAccountId == rt.config.id) {
      _classMicPublishingAccountId = '';
      await platform.stopClassMicPublish();
    }
    await _syncForegroundService();
    notifyListeners();
  }

  Future<({bool ok, String path, String error})> saveSharedItemToGallery(SharedClassItem item) async {
    final ext = item.mime.contains('jpeg') || item.mime.contains('jpg') ? 'jpg' : 'png';
    final cleanTitle = item.title
        .replaceAll(RegExp(r'[<>:"/\\|?*\r\n\t]+'), '_')
        .trim();
    final stem = cleanTitle.length > 40 ? cleanTitle.substring(0, 40) : (cleanTitle.isEmpty ? 'slide' : cleanTitle);
    final fileName = '${stem}_${DateTime.now().millisecondsSinceEpoch}.$ext';
    return platform.saveImageToGallery(
      bytes: item.imageBytes,
      fileName: fileName,
      mimeType: item.mime,
    );
  }

  Future<bool> shareSharedItem(SharedClassItem item) async {
    final ext = item.mime.contains('jpeg') || item.mime.contains('jpg') ? 'jpg' : 'png';
    return platform.shareImageFile(
      bytes: item.imageBytes,
      fileName: 'makehazerim_slide.$ext',
      mimeType: item.mime,
    );
  }

  Future<void> askGeminiAboutSharedImage(SharedClassItem item) async {
    currentTabIndex = 4;
    notifyListeners();
    if (!geminiService.isConnected) {
      await connectGeminiLive();
      await Future<void>.delayed(const Duration(milliseconds: 900));
      if (!geminiService.isConnected) return;
    }
    final pageInfo = (item.pageNum > 0 && item.pageCount > 0)
        ? ' (صفحه ${item.pageNum} از ${item.pageCount})'
        : '';
    final prompt =
        'این تصویر مربوط به «${item.title}»$pageInfo در کلاس زنده ادوبی کانکت است. '
        'لطفاً محتوای آن را به‌صورت خلاصه، شفاف و به فارسی توضیح بده و اگر سؤال یا تمرینی در آن هست، حلش کن.';
    _streamingUserId = '';
    _streamingModelId = '';
    _addGeminiFeed('system', '🖼 تصویر «${item.title}»$pageInfo برای تحلیل به جمنای ارسال شد.');
    geminiService.sendImageAndText(item.imageBytes, prompt, mimeType: item.mime);
  }

  bool sendManualChatMessage(String text, {String? accountId}) {
    final rt = accountId != null ? runtimes[accountId] : activeRuntime;
    if (rt == null || rt.watcher == null) return false;
    final clean = text.trim();
    if (clean.isEmpty) return false;
    final ok = rt.watcher!.sendManualMessage(clean);
    if (ok && rt.activeReportSessionId != null) {
      reportsRepo.recordMessage(
        sessionId: rt.activeReportSessionId!,
        kind: 'manual',
        text: clean,
        iranNow: iranClock.nowIran(),
      );
    }
    return ok;
  }

  void clearChatFeed(String accountId) {
    runtimes[accountId]?.messages.clear();
    notifyListeners();
  }

  List<ChatHistorySessionSummary> getOldChatSessions([String? accountId]) =>
      chatHistoryRepo.getSessions(accountId ?? activeRuntime.config.id);

  List<ChatMessage> getOldChatSessionMessages(String sessionId, [String? accountId]) =>
      chatHistoryRepo.getSessionMessages(accountId ?? activeRuntime.config.id, sessionId);

  void loadOldChatSessionIntoFeed(String sessionId, [String? accountId]) {
    final aid = accountId ?? activeRuntime.config.id;
    final rt = runtimes[aid];
    if (rt == null) return;
    final msgs = chatHistoryRepo.getSessionMessages(aid, sessionId);
    if (msgs.isEmpty) return;
    rt.messages
      ..clear()
      ..addAll(msgs);
    notifyListeners();
  }

  Future<void> clearSavedChatHistory([String? accountId]) async {
    final aid = accountId ?? activeRuntime.config.id;
    await chatHistoryRepo.clearAccountHistory(aid);
    notifyListeners();
  }

  void setChatFilter(String filter) {
    chatFilter = filter;
    notifyListeners();
  }

  void setChatSearch(String q) {
    chatSearchQuery = q;
    notifyListeners();
  }

  List<ChatMessage> filteredActiveMessages() {
    final q = chatSearchQuery.trim().toLowerCase();
    return activeRuntime.messages.where((m) {
      switch (chatFilter) {
        case 'public':
          if (m.type != 0) return false;
        case 'private':
          if (m.type != 2) return false;
        case 'presenters':
          if (m.type != 1) return false;
        case 'hosts':
          if (m.type != 5) return false;
      }
      if (q.isNotEmpty) {
        final hay = '${m.sender} ${m.text} ${m.podName}'.toLowerCase();
        if (!hay.contains(q)) return false;
      }
      return true;
    }).toList();
  }

  // Timer controls
  void setTimerDuration(String accountId, {int? hours, int? minutes, int? seconds}) {
    final rt = runtimes[accountId];
    if (rt == null) return;
    if (hours != null) rt.timerHours = hours.clamp(0, 23);
    if (minutes != null) rt.timerMinutes = minutes.clamp(0, 59);
    if (seconds != null) rt.timerSeconds = seconds.clamp(0, 59);
    notifyListeners();
  }

  Future<String?> startTimer(String accountId) async {
    final rt = runtimes[accountId];
    if (rt == null) return 'اکانت یافت نشد.';
    if (rt.config.roomUrl.trim().isEmpty) {
      return 'ابتدا لینک اتاق ادوبی کانکت را وارد کنید.';
    }
    final totalSecs = rt.timerHours * 3600 + rt.timerMinutes * 60 + rt.timerSeconds;
    if (totalSecs <= 0) return 'مدت زمان تایمر باید بیشتر از صفر باشد.';

    final deadline = DateTime.now().add(Duration(seconds: totalSecs));
    rt.timerDeadline = deadline;
    await platform.scheduleExactAlarm(
      alarmId: 200 + (accountId.hashCode.abs() % 500),
      triggerAt: deadline,
      title: 'تایمر اتصال به کلاس (${rt.config.label})',
      body: 'زمان اتصال خودکار به اتاق ادوبی کانکت فرا رسید.',
    );
    await _syncForegroundService();
    addLog('info', '⏱ تایمر اتصال خودکار تنظیم شد: ${formatCountdown(totalSecs)}', accountLabel: rt.config.label);
    notifyListeners();
    return null;
  }

  Future<void> cancelTimer(String accountId) async {
    final rt = runtimes[accountId];
    if (rt == null) return;
    rt.timerDeadline = null;
    await platform.cancelExactAlarm(200 + (accountId.hashCode.abs() % 500));
    await _syncForegroundService();
    notifyListeners();
  }

  // ---------------------------------------------------------------------------
  // Vadana Login, Course Schedule & Multi-Account Automation
  // ---------------------------------------------------------------------------

  Future<List<VadamapUnit>> searchVadamapUnits(String query, {bool forceRefresh = false}) async {
    final vm = vadamapService;
    if (vm == null) return const [];
    return vm.searchUnits(query, forceRefresh: forceRefresh);
  }

  void setAccountVadanaSelection(
    String accountId, {
    required String provinceName,
    required String unitName,
    required String termTitle,
    required String termUrl,
  }) {
    final rt = runtimes[accountId];
    if (rt == null) return;
    rt.config.provinceName = provinceName;
    rt.config.unitName = unitName;
    rt.config.termTitle = termTitle;
    rt.config.termUrl = termUrl;
    settingsRepo.save(settings);
    notifyListeners();
  }

  Future<String?> loginVadana(
    String accountId, {
    required String termUrl,
    required String studentId,
    required String password,
    required bool rememberPassword,
  }) async {
    final rt = runtimes[accountId];
    if (rt == null) return 'اکانت یافت نشد.';
    if (termUrl.trim().isEmpty || studentId.trim().isEmpty || password.isEmpty) {
      return 'آدرس ترم، شماره دانشجویی و رمز عبور الزامی هستند.';
    }

    rt.isLoggingInVadana = true;
    rt.vadanaError = '';
    notifyListeners();

    try {
      final client = VadanaClient();
      final res = await client.login(termUrl.trim(), studentId.trim(), password);
      rt.vadanaClient = client;
      rt.cachedPassword = password;
      rt.config.termUrl = termUrl.trim();
      rt.config.studentId = studentId.trim();
      rt.config.studentName = res.studentName;
      rt.config.rememberPassword = rememberPassword;
      rt.config.cachedCourses
        ..clear()
        ..addAll(res.courses);

      if (rememberPassword) {
        await settingsRepo.saveAccountPassword(accountId, password);
      } else {
        await settingsRepo.deleteAccountPassword(accountId);
      }
      await settingsRepo.save(settings);
      _evaluateAccountSchedule(rt, iranClock.nowIran());
      addLog(
        'info',
        '✓ ورود موفق به وادانا (${res.studentName.isNotEmpty ? res.studentName : studentId}) — ${toPersianDigits(res.courses.length)} درس بارگذاری شد.',
        accountLabel: rt.config.label,
      );
      return null;
    } catch (e) {
      rt.vadanaError = '$e';
      addLog('error', 'خطای ورود به وادانا: $e', accountLabel: rt.config.label);
      return '$e';
    } finally {
      rt.isLoggingInVadana = false;
      notifyListeners();
    }
  }

  Future<String?> refreshVadanaCourses(String accountId) async {
    final rt = runtimes[accountId];
    if (rt == null) return 'اکانت یافت نشد.';
    rt.isRefreshingCourses = true;
    notifyListeners();

    try {
      var vc = rt.vadanaClient;
      ({String studentName, List<CourseInfo> courses}) res;
      if (vc == null || !vc.loggedIn) {
        if (rt.config.termUrl.isEmpty || rt.config.studentId.isEmpty || rt.cachedPassword.isEmpty) {
          throw Exception('ابتدا در تب «ورود وادانا» وارد سامانه شوید.');
        }
        vc = VadanaClient();
        res = await vc.login(rt.config.termUrl, rt.config.studentId, rt.cachedPassword);
        rt.vadanaClient = vc;
      } else {
        try {
          res = await vc.refreshCourses();
        } catch (e) {
          if (!e.toString().contains('SESSION_EXPIRED')) rethrow;
          vc = VadanaClient();
          res = await vc.login(rt.config.termUrl, rt.config.studentId, rt.cachedPassword);
          rt.vadanaClient = vc;
        }
      }

      if (res.studentName.isNotEmpty) rt.config.studentName = res.studentName;
      rt.config.cachedCourses
        ..clear()
        ..addAll(res.courses);
      await settingsRepo.save(settings);
      _evaluateAccountSchedule(rt, iranClock.nowIran());
      addLog('info', 'لیست دروس بروزرسانی شد (${toPersianDigits(res.courses.length)} درس).', accountLabel: rt.config.label);
      return null;
    } catch (e) {
      return '$e';
    } finally {
      rt.isRefreshingCourses = false;
      notifyListeners();
    }
  }

  Future<void> updateAccountAutomation(
    String accountId, {
    bool? enabled,
    int? preJoinMins,
    bool? disconnectOnEnd,
    bool? switchToChat,
  }) async {
    final rt = runtimes[accountId];
    if (rt == null) return;
    if (enabled != null) {
      rt.config.automationEnabled = enabled;
      if (enabled) {
        rt.autoJoinPhase = 'waiting';
        rt.autoJoinMessage = 'ورود خودکار روشن شد — در حال بررسی برنامه کلاسی...';
        rt.autoJoinAttempts = 0;
        rt.lastAutoJoinAttempt = null;
        rt.autoJoinNextRetryAt = null;
        rt.autoNotifiedFailKey = '';
        rt.autoNotifiedWaitKey = '';
      } else {
        rt.autoJoinPhase = 'off';
        rt.autoJoinMessage = 'ورود خودکار خاموش است.';
        rt.autoJoinNextRetryAt = null;
      }
    }
    if (preJoinMins != null) rt.config.preJoinMins = preJoinMins.clamp(-30, 30);
    if (disconnectOnEnd != null) rt.config.disconnectOnEnd = disconnectOnEnd;
    if (switchToChat != null) rt.config.switchToChat = switchToChat;
    await settingsRepo.save(settings);
    _evaluateAccountSchedule(rt, iranClock.nowIran());
    await _syncForegroundService();
    notifyListeners();
  }

  Future<String?> retryActiveAutoJoinNow(String accountId) async {
    final rt = runtimes[accountId];
    if (rt == null) return 'اکانت یافت نشد.';
    _evaluateAccountSchedule(rt, iranClock.nowIran());
    final occ = rt.currentOccurrence;
    if (occ == null) {
      return 'در این لحظه کلاس فعالی در برنامه هفتگی وجود ندارد.';
    }
    rt.lastAutoJoinAttempt = null;
    rt.autoJoinNextRetryAt = null;
    rt.autoNotifiedFailKey = '';
    return joinCourseNow(accountId, occ.course, isAuto: true);
  }

  Future<String?> joinCourseNow(String accountId, CourseInfo course, {bool isAuto = false}) async {
    final rt = runtimes[accountId];
    if (rt == null) return 'اکانت یافت نشد.';
    if (isAuto && rt.isJoiningAuto) return null;
    if (isAuto) {
      rt.isJoiningAuto = true;
      rt.autoJoinAttempts += 1;
      rt.autoJoinPhase = 'attempting';
      rt.autoJoinMessage =
          'در حال دریافت لینک و ورود به «${course.title}» (تلاش ${toPersianDigits(rt.autoJoinAttempts)})...';
      notifyListeners();
      unawaited(_syncForegroundService());
    }

    try {
      var vc = rt.vadanaClient;
      if (vc == null || !vc.loggedIn) {
        if (rt.config.termUrl.isEmpty || rt.config.studentId.isEmpty || rt.cachedPassword.isEmpty) {
          const msg = 'ابتدا در تب «وادانا» با ذخیره رمز وارد سامانه شوید.';
          if (isAuto) _recordAutoJoinOutcome(rt, course.title, phase: 'failed', message: msg);
          return msg;
        }
        vc = VadanaClient();
        await vc.login(rt.config.termUrl, rt.config.studentId, rt.cachedPassword);
        rt.vadanaClient = vc;
      }

      var res = await vc.tryGetAdobeConnectUrl(course);
      if (res.status == 'session_expired' && rt.cachedPassword.isNotEmpty) {
        vc = VadanaClient();
        await vc.login(rt.config.termUrl, rt.config.studentId, rt.cachedPassword);
        rt.vadanaClient = vc;
        res = await vc.tryGetAdobeConnectUrl(course);
      }

      if (res.status == 'ok' && res.url != null && res.url!.isNotEmpty) {
        final err = await connectAccount(
          accountId,
          overrideUrl: res.url,
          entryMode: isAuto ? 'auto' : 'manual',
          courseTitle: course.title,
        );
        if (err == null) {
          rt.autoJoinedCurrent = isAuto;
          rt.activeAutoCourseId = course.courseId;
          if (isAuto) {
            rt.autoJoinPhase = 'connected';
            rt.autoJoinMessage = 'ورود خودکار به «${course.title}» انجام شد.';
            rt.autoJoinAttempts = 0;
            rt.autoJoinNextRetryAt = null;
            rt.autoNotifiedFailKey = '';
            rt.autoNotifiedWaitKey = '';
            if (settings.notificationsEnabled) {
              unawaited(platform.showNotification(
                id: 6300 + accountId.hashCode.abs() % 50,
                title: '✅ ورود خودکار موفق (${rt.config.label})',
                body: 'وارد کلاس «${course.title}» شدید.',
              ));
            }
          }
          if (rt.config.switchToChat && settings.activeAccountId == accountId) {
            currentTabIndex = 0;
          }
          notifyListeners();
        } else if (isAuto) {
          _recordAutoJoinOutcome(rt, course.title, phase: 'failed', message: err);
        }
        return err;
      }
      if (res.status == 'not_open') {
        final msg = 'کلاس «${course.title}» هنوز توسط استاد باز نشده است.';
        if (isAuto) _recordAutoJoinOutcome(rt, course.title, phase: 'not_open', message: msg);
        return msg;
      }
      const expMsg = 'نشست وادانا منقضی شده؛ دوباره وارد شوید.';
      if (isAuto) _recordAutoJoinOutcome(rt, course.title, phase: 'failed', message: expMsg);
      return expMsg;
    } catch (e) {
      final rawErr = '$e';
      final friendly = vpnStatus.viaVpn && !settings.bypassVpnForClasses
          ? 'خطای شبکه (VPN روشن است و بایپس خاموش است): $rawErr'
          : (vpnStatus.viaVpn
              ? 'خطای اتصال به دانشگاه با VPN روشن — از تنظیمات VPN برنامه را استثنا کنید ($rawErr)'
              : rawErr);
      if (isAuto) _recordAutoJoinOutcome(rt, course.title, phase: 'failed', message: friendly);
      return friendly;
    } finally {
      if (isAuto) {
        rt.isJoiningAuto = false;
        unawaited(_syncForegroundService());
        notifyListeners();
      }
    }
  }

  void _recordAutoJoinOutcome(
    AccountRuntime rt,
    String courseTitle, {
    required String phase,
    required String message,
  }) {
    rt.autoJoinPhase = phase;
    rt.autoJoinMessage = message;
    rt.autoJoinNextRetryAt = DateTime.now().add(const Duration(seconds: 30));
    if (!settings.notificationsEnabled) return;
    if (phase == 'not_open') {
      final wkey = 'wait|$courseTitle|${rt.currentOccurrence?.startDt.toIso8601String() ?? ''}';
      if (rt.autoNotifiedWaitKey != wkey) {
        rt.autoNotifiedWaitKey = wkey;
        unawaited(platform.showNotification(
          id: 6300 + rt.config.id.hashCode.abs() % 50,
          title: '⏳ منتظر شروع کلاس (${rt.config.label})',
          body: 'کلاس «$courseTitle» هنوز باز نشده؛ هر ۳۰ ثانیه دوباره بررسی می‌شود.',
        ));
      }
    } else if (phase == 'failed') {
      final fkey = 'fail|$courseTitle|${message.length > 40 ? message.substring(0, 40) : message}';
      if (rt.autoNotifiedFailKey != fkey) {
        rt.autoNotifiedFailKey = fkey;
        unawaited(platform.showNotification(
          id: 6300 + rt.config.id.hashCode.abs() % 50,
          title: '❌ ورود خودکار ناموفق (${rt.config.label})',
          body: message.length > 140 ? '${message.substring(0, 140)}…' : message,
        ));
      }
    }
  }

  void _evaluateAccountSchedule(AccountRuntime rt, DateTime iranNow) {
    final eval = evaluateSchedule(
      rt.config.cachedCourses,
      iranNow,
      preJoinMinutes: rt.config.preJoinMins,
    );
    rt.currentOccurrence = eval.active.isNotEmpty ? eval.active.first : null;
    rt.nextOccurrence = eval.next;

    // Schedule exact Android wake alarm ONCE per occurrence (never spam every second!)
    if (rt.config.automationEnabled && eval.next != null) {
      final secsUntilJoin =
          eval.next!.secondsUntilStart - (rt.config.preJoinMins * 60);
      final alarmKey =
          '${eval.next!.course.courseId}|${eval.next!.startDt.toIso8601String()}|${rt.config.preJoinMins}';
      if (secsUntilJoin > 15 &&
          secsUntilJoin < 86400 * 3 &&
          rt.lastScheduledAlarmKey != alarmKey) {
        rt.lastScheduledAlarmKey = alarmKey;
        final trigger = DateTime.now().add(Duration(seconds: secsUntilJoin.round()));
        unawaited(platform.scheduleExactAlarm(
          alarmId: 800 + (rt.config.id.hashCode.abs() % 500),
          triggerAt: trigger,
          title: 'شروع کلاس: ${eval.next!.course.title}',
          body: 'اکانت «${rt.config.label}» آماده ورود خودکار به کلاس است.',
        ));
      }
    }
  }

  void _tickSecond() {
    final nowIran = iranClock.nowIran();
    if (iranClock.needsResync()) {
      unawaited(iranClock.syncNow());
    }

    var changed = false;
    for (final rt in runtimes.values) {
      // 1. Auto-connect countdown timer
      if (rt.timerDeadline != null) {
        changed = true;
        if (!DateTime.now().isBefore(rt.timerDeadline!)) {
          rt.timerDeadline = null;
          addLog('info', '⏰ زمان تایمر به پایان رسید؛ شروع اتصال خودکار...', accountLabel: rt.config.label);
          unawaited(connectAccount(rt.config.id, entryMode: 'auto'));
        }
      }

      // 2. Vadana automation evaluator
      if (rt.config.cachedCourses.isNotEmpty) {
        _evaluateAccountSchedule(rt, nowIran);
        final activeOcc = rt.currentOccurrence;
        if (rt.config.automationEnabled) {
          if (activeOcc != null) {
            final isAlreadyInThisClass =
                (rt.isConnected || rt.isBusyConnecting) &&
                rt.activeAutoCourseId == activeOcc.course.courseId;
            final cooldownOk = rt.lastAutoJoinAttempt == null ||
                DateTime.now().difference(rt.lastAutoJoinAttempt!).inSeconds >= 30;
            if (!isAlreadyInThisClass && !rt.isJoiningAuto && cooldownOk) {
              rt.lastAutoJoinAttempt = DateTime.now();
              rt.activeAutoEndDt = activeOcc.endDt;
              addLog('info', '⚡ تلاش ورود خودکار به «${activeOcc.course.title}»...', accountLabel: rt.config.label);
              unawaited(joinCourseNow(rt.config.id, activeOcc.course, isAuto: true).then((err) {
                if (err != null) {
                  addLog('warn', 'ورود خودکار (${activeOcc.course.title}): $err', accountLabel: rt.config.label);
                }
              }));
            }
          } else if (rt.autoJoinedCurrent &&
              rt.config.disconnectOnEnd &&
              rt.isConnected) {
            addLog('info', '⏱ پایان زمان کلاس؛ قطع خودکار اتصال.', accountLabel: rt.config.label);
            rt.autoJoinPhase = 'waiting';
            rt.autoJoinMessage = 'کلاس قبلی پایان یافت؛ در انتظار کلاس بعدی.';
            unawaited(disconnectAccount(rt.config.id, reason: 'پایان زمان کلاس (اتوماسیون)'));
          } else if (!rt.isConnected && rt.autoJoinPhase != 'waiting') {
            rt.autoJoinPhase = 'waiting';
            rt.autoJoinMessage = '';
          }
        }
      }
    }

    if (changed || anyAutomationEnabled || anyAccountConnected) {
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Quizzes Convenience Wrappers (wired to active account's Vadana credentials)
  // ---------------------------------------------------------------------------

  Future<void> scanActiveAccountQuizzes() {
    final rt = activeRuntime;
    return examController.scanQuizzes(
      vadanaClient: rt.vadanaClient,
      courses: rt.config.cachedCourses,
      termUrl: rt.config.termUrl,
      username: rt.config.studentId,
      password: rt.cachedPassword,
      onVadanaSync: (vc, refreshed) {
        rt.vadanaClient = vc;
        if (refreshed.isNotEmpty) {
          rt.config.cachedCourses
            ..clear()
            ..addAll(refreshed);
          settingsRepo.save(settings);
        }
      },
    );
  }

  Future<String?> openQuizRules(QuizInfo quiz) {
    final rt = activeRuntime;
    return examController.openQuizRules(
      quiz: quiz,
      vadanaClient: rt.vadanaClient,
      termUrl: rt.config.termUrl,
      username: rt.config.studentId,
      password: rt.cachedPassword,
      onVadanaSync: (vc) => rt.vadanaClient = vc,
    );
  }

  // ---------------------------------------------------------------------------
  // Gemini Live Voice & Text Assistant + 24 App Tools
  // ---------------------------------------------------------------------------

  void _addGeminiFeed(String role, String text) {
    final clean = text.trim();
    if (clean.isEmpty) return;
    geminiFeed.add(GeminiFeedEntry(
      id: '${DateTime.now().microsecondsSinceEpoch}_${geminiFeed.length}',
      role: role,
      text: clean,
      timeStr: formatTimeHms(iranClock.nowIran()),
    ));
    if (geminiFeed.length > 180) {
      geminiFeed.removeRange(0, geminiFeed.length - 180);
    }
    notifyListeners();
  }

  void _appendStreamTranscript(String role, String delta) {
    if (delta.isEmpty) return;
    final currentId = role == 'user' ? _streamingUserId : _streamingModelId;
    if (currentId.isNotEmpty) {
      final idx = geminiFeed.lastIndexWhere((e) => e.id == currentId);
      if (idx != -1) {
        geminiFeed[idx] = geminiFeed[idx].copyWith(text: geminiFeed[idx].text + delta);
        notifyListeners();
        return;
      }
    }
    final newId = '${DateTime.now().microsecondsSinceEpoch}_$role';
    if (role == 'user') {
      _streamingUserId = newId;
    } else {
      _streamingModelId = newId;
    }
    geminiFeed.add(GeminiFeedEntry(
      id: newId,
      role: role,
      text: delta,
      timeStr: formatTimeHms(iranClock.nowIran()),
    ));
    if (geminiFeed.length > 180) {
      geminiFeed.removeRange(0, geminiFeed.length - 180);
    }
    notifyListeners();
  }

  Future<void> connectGeminiLive() async {
    await refreshPermissionsAndVpn();
    if (geminiApiKey.trim().isEmpty) {
      _addGeminiFeed('error', 'کلید API جمنای تنظیم نشده است. از تب «تنظیمات» وارد کنید.');
      return;
    }

    final hasProxy = settings.geminiProxyUrl.trim().isNotEmpty;
    if (settings.geminiRequireVpn && !vpnStatus.viaVpn && !hasProxy) {
      geminiState = 'error';
      geminiStatusText = 'عدم اتصال VPN';
      _addGeminiFeed(
        'error',
        'اتصال VPN فعال نیست؛ برای جلوگیری از عبور مستقیم ترافیک جمنای، اتصال متوقف شد. '
        'لطفاً VPN (مثل Happ / v2rayNG) را روشن کنید یا پراکسی محلی را در تنظیمات وارد کنید.',
      );
      notifyListeners();
      return;
    }

    await platform.initAudioPlayback(sampleRate: 24000);
    await platform.setSpeakerphone(true);

    geminiState = 'connecting';
    geminiStatusText = 'در حال اتصال...';
    notifyListeners();

    await geminiService.connect(
      apiKey: geminiApiKey,
      model: settings.geminiModel,
      voice: settings.geminiVoice,
      thinkingLevel: settings.geminiThinkingLevel,
      proxyUrl: settings.geminiProxyUrl,
    );
  }

  Future<void> disconnectGeminiLive() async {
    await _stopMicStreaming();
    await platform.stopAudioPlayback();
    await geminiService.disconnect();
    geminiState = 'disconnected';
    geminiStatusText = 'قطع';
    audioLevel = 0.0;
    await _syncForegroundService();
    notifyListeners();
  }

  Future<void> toggleMicMute() async {
    micMuted = !micMuted;
    if (geminiState == 'connected') {
      if (micMuted) {
        await _stopMicStreaming();
        geminiService.sendAudioStreamEnd();
      } else {
        await _startMicStreaming();
      }
      await _syncForegroundService();
    }
    notifyListeners();
  }

  Future<void> toggleSpeakerMute() async {
    speakerMuted = !speakerMuted;
    if (speakerMuted) {
      await platform.flushAudioPlayback();
    }
    notifyListeners();
  }

  Future<void> _startMicStreaming() async {
    if (micMuted) return;
    if (!permissions.microphoneGranted) {
      final ok = await platform.requestMicrophone();
      await refreshPermissionsAndVpn();
      if (!ok) {
        _addGeminiFeed('error', 'مجوز میکروفون برای گفتگوی صوتی داده نشد (از تب تنظیمات فعال کنید).');
        micMuted = true;
        return;
      }
    }
    final started = await platform.startMicCapture();
    if (!started) return;
    await _micSub?.cancel();
    _micSub = platform.micPcmStream.listen((pcm) {
      if (!micMuted && geminiService.isConnected) {
        geminiService.sendAudioPcm(pcm);
        audioLevel = _computeRmsLevel(pcm);
        notifyListeners();
      }
    });
  }

  Future<void> _stopMicStreaming() async {
    await _micSub?.cancel();
    _micSub = null;
    await platform.stopMicCapture();
    audioLevel = 0.0;
  }

  double _computeRmsLevel(Uint8List pcm16) {
    if (pcm16.length < 4) return 0.0;
    final bd = ByteData.sublistView(pcm16);
    var sumSq = 0.0;
    final samples = pcm16.length ~/ 2;
    for (var i = 0; i < samples; i += 4) {
      final s = bd.getInt16(i * 2, Endian.little) / 32768.0;
      sumSq += s * s;
    }
    final rms = math.sqrt(sumSq / math.max(1, samples ~/ 4));
    return (rms * 4.5).clamp(0.0, 1.0);
  }

  void sendGeminiText(String text) {
    final clean = text.trim();
    if (clean.isEmpty) return;
    if (!geminiService.isConnected) {
      _addGeminiFeed('error', 'ابتدا به Gemini Live متصل شوید.');
      return;
    }
    _streamingUserId = '';
    _streamingModelId = '';
    _addGeminiFeed('user', clean);

    // Automatically append active exam toggle footer if exam is open & toggles ON
    final notice = examController.getGeminiControlStatusNotice();
    final payload = notice.isNotEmpty ? '$clean\n\n$notice' : clean;
    geminiService.sendText(payload);
  }

  /// Text-first exam question extraction -> sends clean text & numbered options + active toggle footer!
  /// Attaches embedded image bytes ONLY when question has an actual embedded image.
  Future<void> sendCurrentExamQuestionToGemini() async {
    if (!examController.attemptActive) {
      _addGeminiFeed('system', 'هیچ آزمون فعالی در حال اجرا نیست.');
      return;
    }
    if (!geminiService.isConnected) {
      await connectGeminiLive();
      await Future<void>.delayed(const Duration(milliseconds: 900));
      if (!geminiService.isConnected) return;
    }

    final prompt = examController.buildCurrentQuestionPrompt(includeInstruction: true);
    if (prompt.isEmpty) return;
    final embeddedImg = examController.getEmbeddedQuestionImageBytes();
    final qNum = examController.currentQuestion?.number ?? 0;

    _streamingUserId = '';
    _streamingModelId = '';
    if (embeddedImg != null && embeddedImg.isNotEmpty) {
      _addGeminiFeed('system', '📄+🖼 متن سؤال ${toPersianDigits(qNum)} و تصویر پیوست آن برای جمنای ارسال شد.');
      geminiService.sendImageAndText(embeddedImg, prompt);
    } else {
      _addGeminiFeed('system', '📄 متن سؤال ${toPersianDigits(qNum)} و گزینه‌ها استخراج و برای جمنای ارسال شد (بدون مصرف تصویر).');
      geminiService.sendText(prompt);
    }
  }

  Future<void> analyzeQuizWithGemini(String prompt) async {
    currentTabIndex = 4;
    notifyListeners();
    if (!geminiService.isConnected) {
      await connectGeminiLive();
      await Future<void>.delayed(const Duration(milliseconds: 900));
    }
    if (geminiService.isConnected) {
      sendGeminiText(prompt);
    }
  }

  void clearGeminiFeed() {
    geminiFeed.clear();
    _streamingUserId = '';
    _streamingModelId = '';
    notifyListeners();
  }

  void _onGeminiEvent(String ev, Map<String, dynamic> payload) {
    switch (ev) {
      case 'status':
        geminiState = (payload['state'] ?? 'disconnected').toString();
        geminiStatusText = (payload['text'] ?? '').toString();
        if (geminiState == 'connected') {
          _addGeminiFeed('system', '✓ متصل به Gemini Live (${settings.geminiModel} • تفکر ${settings.geminiThinkingLevel})');
          if (!micMuted) unawaited(_startMicStreaming());
          unawaited(_syncForegroundService());
        } else if (geminiState == 'disconnected') {
          unawaited(_stopMicStreaming());
          unawaited(_syncForegroundService());
        }
      case 'audio_chunk':
        final pcm = payload['pcm'];
        if (!speakerMuted && pcm is Uint8List && pcm.isNotEmpty) {
          unawaited(platform.writeAudioPcm(pcm));
          audioLevel = _computeRmsLevel(pcm);
        }
      case 'interrupted':
        _streamingModelId = '';
        unawaited(platform.flushAudioPlayback());
      case 'user_transcript':
        _streamingModelId = '';
        _appendStreamTranscript('user', (payload['text'] ?? '').toString());
      case 'model_transcript':
        _streamingUserId = '';
        _appendStreamTranscript('model', (payload['text'] ?? '').toString());
      case 'turn_complete':
        _streamingUserId = '';
        _streamingModelId = '';
        audioLevel = 0.0;
      case 'tool_called':
        _addGeminiFeed('tool', '⚙ ابزار: ${payload['name']}');
      case 'image_sent':
        _addGeminiFeed('tool', '🖼 تصویر پیوست سؤال ارسال شد');
      case 'info':
        _addGeminiFeed('system', (payload['text'] ?? '').toString());
      case 'error':
        _addGeminiFeed('error', (payload['text'] ?? '').toString());
    }
    notifyListeners();
  }

  Future<Map<String, dynamic>> _executeGeminiTool(String name, Map<String, dynamic> args) async {
    switch (name) {
      case 'get_app_overview':
        return {
          'app_name': appNameFa,
          'version': appVersion,
          'platform': 'Android (Flutter)',
          'active_tab_index': currentTabIndex,
          'active_account_id': activeRuntime.config.id,
          'active_account_label': activeRuntime.config.label,
          'theme': settings.isDark ? 'dark' : 'light',
          'accent': settings.accentTheme,
          'active_exam_in_progress': examController.attemptActive,
          'vpn': {'via_vpn': vpnStatus.viaVpn, 'detail': vpnStatus.detail},
          'accounts': [
            for (final rt in allRuntimes)
              {
                'id': rt.config.id,
                'label': rt.config.label,
                'student_name': rt.config.studentName,
                'connected': rt.isConnected,
                'room_title': rt.roomTitle,
                'unread': rt.unreadCount,
                'automation_enabled': rt.config.automationEnabled,
              },
          ],
        };

      case 'list_accounts':
        return {
          'active_account_id': activeRuntime.config.id,
          'accounts': [
            for (final rt in allRuntimes)
              {
                'id': rt.config.id,
                'label': rt.config.label,
                'student_name': rt.config.studentName,
                'state': rt.connState,
                'room_title': rt.roomTitle,
                'messages_count': rt.messages.length,
                'unread_count': rt.unreadCount,
                'automation_enabled': rt.config.automationEnabled,
              },
          ],
        };

      case 'switch_account':
        final target = resolveAccount(args['account']?.toString());
        if (target == null) return {'ok': false, 'error': 'اکانت مورد نظر یافت نشد.'};
        switchAccount(target.config.id);
        return {'ok': true, 'active_account': target.config.label};

      case 'navigate_app':
        const pageMap = {
          'chat': 0,
          'connection': 1,
          'automation': 2,
          'quizzes': 3,
          'gemini': 4,
          'reports': 5,
          'settings': 6,
          'share': 7,
          'images': 7,
        };
        final p = (args['page'] ?? '').toString().toLowerCase();
        if (pageMap.containsKey(p)) selectTab(pageMap[p]!);
        return {'ok': true, 'active_tab': p};

      case 'get_shared_class_media':
        final rt = resolveAccount(args['account']?.toString()) ?? activeRuntime;
        final item = rt.activeSharedItem;
        if (item == null) {
          return {
            'ok': true,
            'has_image': false,
            'status': rt.shareStatus.status,
            'status_text': rt.shareStatus.text,
            'gallery_count': 0,
          };
        }
        final resp = <String, dynamic>{
          'ok': true,
          'has_image': true,
          'title': item.title,
          'kind': item.kind,
          'page_num': item.pageNum,
          'page_count': item.pageCount,
          'gallery_count': rt.sharedImages.length,
          'when': item.whenStr,
        };
        if (args['include_image'] != false && item.imageBytes.isNotEmpty) {
          resp['__realtime_video_jpeg_b64__'] = base64Encode(item.imageBytes);
          resp['__realtime_video_mime__'] = item.mime;
        }
        return resp;

      case 'update_app_ui_preferences':
        updateAppearance(
          isDark: args['theme'] == null ? null : args['theme'] != 'light',
          accentTheme: args['accent']?.toString(),
          notificationsEnabled: args['desktop_notify'] as bool?,
          soundAlert: args['sound_alert'] as bool?,
        );
        return {'ok': true};

      case 'get_live_chat_messages':
        final rt = resolveAccount(args['account']?.toString()) ?? activeRuntime;
        final limit = ((args['limit'] as num?)?.toInt() ?? 25).clamp(1, 80);
        final ftype = (args['filter_type'] ?? 'all').toString().toLowerCase();
        final sq = (args['search_query'] ?? '').toString().toLowerCase();
        final filtered = rt.messages.where((m) {
          if (ftype == 'public' && m.type != 0) return false;
          if (ftype == 'private' && m.type != 2) return false;
          if (ftype == 'presenters' && m.type != 1) return false;
          if (ftype == 'hosts' && m.type != 5) return false;
          if (sq.isNotEmpty && !'${m.sender} ${m.text}'.toLowerCase().contains(sq)) return false;
          return true;
        }).toList();
        final tail = filtered.length > limit ? filtered.sublist(filtered.length - limit) : filtered;
        return {
          'account': rt.config.label,
          'connected': rt.isConnected,
          'room_title': rt.roomTitle,
          'online_users': rt.onlineUsers,
          'messages': [
            for (final m in tail)
              {'time': m.whenStr, 'type': m.label, 'sender': m.sender, 'text': m.text},
          ],
        };

      case 'send_chat_message':
        final rt = resolveAccount(args['account']?.toString()) ?? activeRuntime;
        final ok = sendManualChatMessage((args['text'] ?? '').toString(), accountId: rt.config.id);
        return {'ok': ok, 'account': rt.config.label};

      case 'clear_live_chat':
        clearChatFeed(activeRuntime.config.id);
        return {'ok': true};

      case 'control_room_connection':
        final rt = resolveAccount(args['account']?.toString()) ?? activeRuntime;
        final act = (args['action'] ?? '').toString().toLowerCase();
        if (args['url'] != null && args['url'].toString().isNotEmpty) {
          updateAccountRoomConfig(rt.config.id, roomUrl: args['url'].toString());
        }
        if (act == 'set_timer' || act == 'start_timer') {
          setTimerDuration(
            rt.config.id,
            hours: (args['hours'] as num?)?.toInt(),
            minutes: (args['minutes'] as num?)?.toInt(),
            seconds: (args['seconds'] as num?)?.toInt(),
          );
        }
        switch (act) {
          case 'connect':
            final err = await connectAccount(rt.config.id);
            return {'ok': err == null, 'error': err};
          case 'disconnect':
            await disconnectAccount(rt.config.id);
            return {'ok': true};
          case 'start_timer':
            final err = await startTimer(rt.config.id);
            return {'ok': err == null, 'error': err};
          case 'cancel_timer':
            await cancelTimer(rt.config.id);
            return {'ok': true};
          default:
            return {'ok': true};
        }

      case 'get_bot_and_room_settings':
        final c = activeRuntime.config;
        return {
          'account': c.label,
          'has_room_url': c.roomUrl.isNotEmpty,
          'auto_repeat': c.autoRepeat,
          'repeat_count': c.repeatCount,
          'repeat_window': c.repeatWindow,
          'repeat_cooldown': c.repeatCooldown,
          'repeat_distinct_users': c.repeatDistinctUsers,
          'greeting_enabled': c.greetingEnabled,
          'greeting_text': c.greetingText,
        };

      case 'configure_chat_bot':
        updateAccountRoomConfig(
          activeRuntime.config.id,
          autoRepeat: args['auto_repeat'] as bool?,
          repeatCount: (args['repeat_count'] as num?)?.toInt(),
          repeatWindow: (args['repeat_window'] as num?)?.toInt(),
          repeatCooldown: (args['repeat_cooldown'] as num?)?.toInt(),
          repeatDistinctUsers: args['repeat_distinct_users'] as bool?,
          greetingEnabled: args['greeting_enabled'] as bool?,
          greetingText: args['greeting_text']?.toString(),
        );
        return {'ok': true};

      case 'list_courses_and_schedule':
        final rt = activeRuntime;
        return {
          'iran_time': formatTimeHms(iranClock.nowIran()),
          'jalali_date': formatJalaliFull(iranClock.nowIran()),
          'active_class': rt.currentOccurrence?.course.title,
          'next_class': rt.nextOccurrence == null
              ? null
              : {
                  'title': rt.nextOccurrence!.course.title,
                  'slot': rt.nextOccurrence!.slot.displayFa,
                  'seconds_until': rt.nextOccurrence!.secondsUntilStart.round(),
                },
          'courses': [
            for (final c in rt.config.cachedCourses)
              {'id': c.courseId, 'title': c.title, 'slots': c.slots.map((s) => s.displayFa).toList()},
          ],
        };

      case 'get_automation_status':
        final rt = activeRuntime;
        return {
          'account': rt.config.label,
          'enabled': rt.config.automationEnabled,
          'pre_join_mins': rt.config.preJoinMins,
          'disconnect_on_end': rt.config.disconnectOnEnd,
          'courses_count': rt.config.cachedCourses.length,
          'active_class': rt.currentOccurrence?.course.title,
          'next_class': rt.nextOccurrence?.course.title,
        };

      case 'configure_automation':
        await updateAccountAutomation(
          activeRuntime.config.id,
          enabled: args['enabled'] as bool?,
          preJoinMins: (args['pre_join_mins'] as num?)?.toInt(),
          disconnectOnEnd: args['disconnect_on_end'] as bool?,
          switchToChat: args['switch_to_chat'] as bool?,
        );
        if (args['refresh_courses'] == true) {
          unawaited(refreshVadanaCourses(activeRuntime.config.id));
        }
        return {'ok': true};

      case 'list_available_quizzes':
        return {
          'quizzes': [
            for (final q in examController.quizzes)
              {'course': q.courseTitle, 'title': q.title, 'status': q.statusText, 'kind': q.kind},
          ],
        };

      case 'scan_available_quizzes':
        unawaited(scanActiveAccountQuizzes());
        return {'ok': true, 'message': 'اسکن آزمون‌ها آغاز شد.'};

      case 'get_active_exam_status':
        final st = examController.getObserverStatus();
        if (args['include_image'] == true) {
          final img = examController.getEmbeddedQuestionImageBytes();
          if (img != null && img.isNotEmpty) {
            st['__realtime_video_jpeg_b64__'] = base64Encode(img);
            st['__realtime_video_mime__'] = 'image/jpeg';
            st['capture_source'] = 'embedded_question_image';
          }
        }
        return st;

      case 'select_exam_option':
        return examController.requestGeminiExamOption(
          questionNumber: (args['question_number'] as num?)?.toInt(),
          optionNumber: (args['option_number'] as num?)?.toInt(),
          optionId: (args['option_id'] ?? '').toString(),
          optionText: (args['option_text'] ?? '').toString(),
          saveOption: args['save_option'] != false,
          goNext: args['go_next'] as bool?,
          clearSelection: args['clear_selection'] == true,
          reason: (args['reason'] ?? '').toString(),
        );

      case 'navigate_exam_question':
        return examController.requestGeminiExamNavigation(
          direction: (args['direction'] ?? '').toString(),
          questionNumber: (args['question_number'] as num?)?.toInt(),
          allowSkipUnanswered: args['allow_skip_unanswered'] == true,
          reason: (args['reason'] ?? '').toString(),
        );

      case 'confirm_exam_action':
        return examController.resolvePendingGeminiAction(
          args['approve'] == true,
          requestId: (args['request_id'] ?? '').toString(),
          source: 'gemini',
        );

      case 'get_quiz_history_and_answers':
        final list = quizHistoryRepo.searchAttempts(
          query: (args['query'] ?? '').toString(),
          limit: ((args['limit'] as num?)?.toInt() ?? 5).clamp(1, 20),
        );
        return {'attempts': list.map((a) => a.toJson()).toList()};

      case 'get_bot_reports':
        final q = (args['query'] ?? '').toString().toLowerCase();
        final limit = ((args['limit'] as num?)?.toInt() ?? 10).clamp(1, 30);
        final matched = reportsRepo.sessions.where((s) {
          if (q.isEmpty) return true;
          return '${s.displayTitle} ${s.accountLabel} ${s.jalaliFull}'.toLowerCase().contains(q);
        }).take(limit).toList();
        final stats = reportsRepo.computeStats();
        return {
          'stats': {
            'total_sessions': stats.totalSessions,
            'auto_sessions': stats.autoSessions,
            'total_duration': formatDurationFa(stats.totalSecs),
            'bot_messages': stats.botMsgs,
          },
          'sessions': matched.map((s) => s.toJson()).toList(),
        };

      case 'get_progress_overview':
        final stats = reportsRepo.computeStats();
        return {
          'attendance': {
            'total_sessions': stats.totalSessions,
            'total_duration': formatDurationFa(stats.totalSecs),
          },
          'quizzes': quizHistoryRepo.summarizeProgress(),
        };

      case 'get_system_logs':
        final limit = ((args['limit'] as num?)?.toInt() ?? 30).clamp(1, 100);
        return {
          'logs': logs.take(limit).map((l) => '[${l.timeStr}] [${l.level}] ${l.text}').toList(),
        };

      default:
        return {'ok': false, 'error': 'ابزار ناشناخته: $name'};
    }
  }

  @override
  void dispose() {
    _tickTimer?.cancel();
    _micSub?.cancel();
    _classMicSub?.cancel();
    _nativeEventSub?.cancel();
    unawaited(platform.stopClassMicPublish());
    for (final rt in runtimes.values) {
      rt.watcher?.stop();
    }
    geminiService.disconnect();
    examController.dispose();
    super.dispose();
  }
}
