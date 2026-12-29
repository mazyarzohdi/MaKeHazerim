import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../../core/utils/persian_utils.dart';
import '../../data/repositories/persistence_repositories.dart';
import '../../data/services/quiz_api_service.dart';
import '../../data/services/vadana_service.dart';
import '../models/app_models.dart';

enum ExamViewMode { list, rules, inExam, review, result }

/// Complete MVVM Exam Runner & Gemini Permission-Gated Option Controller.
/// Implements 100% of Windows desktop guards:
/// - Text-first question + numbered option extraction (no unnecessary screenshots)
/// - Automatic `[وضعیت فعال کنترل آزمون: ...]` footer
/// - `question_number` lock against stale/out-of-order Gemini calls
/// - Rapid duplicate unnumbered call guard (<750ms after auto-advance)
/// - Hard anti-skip guard blocking unanswered forward navigation
/// - Auto Approve immediate execute + auto-advance + "رفتیم سؤال بعدی" instruction
class ExamRunnerController extends ChangeNotifier {
  ExamRunnerController({
    required this.quizApi,
    required this.historyRepo,
    required this.iranNowGetter,
    this.onActionNotice,
  });

  final QuizApiService quizApi;
  final QuizHistoryRepository historyRepo;
  final DateTime Function() iranNowGetter;
  final void Function(String message)? onActionNotice;

  ExamViewMode viewMode = ExamViewMode.list;
  String activeAccountId = 'acc_1';
  String activeAccountLabel = 'اکانت ۱';

  final Map<String, List<QuizInfo>> _quizzesByAccount = <String, List<QuizInfo>>{};
  List<QuizInfo> get quizzes => _quizzesByAccount[activeAccountId] ?? const <QuizInfo>[];

  bool isScanning = false;
  bool isLoadingRules = false;
  bool isStarting = false;
  bool isSubmitting = false;
  String listStatusText = 'برای مشاهده آزمون‌های دروس خود، روی «بروزرسانی آزمون‌ها» بزنید.';
  String rulesErrorText = '';
  String saveStatusText = 'آماده پاسخ‌دهی';
  String finishResultMessage = '';
  String lastCompletedExamTitle = '';

  QuizSessionInfo? sessionInfo;
  QuizAttemptState? attempt;
  int currentIdx = 0;
  final Map<String, Map<String, dynamic>> answers = <String, Map<String, dynamic>>{};
  final Set<String> syncedQids = <String>{};
  int sequence = 0;
  bool attemptActive = false;
  bool _autoSubmitting = false;
  int _attemptTotalSecs = 0;
  DateTime? _endDeadline;
  int remainingSeconds = 0;
  Timer? _countdownTimer;

  String _attemptAccountId = '';
  String _attemptAccountLabel = '';

  // Embedded question image cache (used ONLY when question has imageUrl)
  final Map<String, Uint8List> imageCache = <String, Uint8List>{};
  bool loadingImage = false;
  String imageError = '';

  // Gemini control toggles & guards
  bool allowGeminiControl = false;
  bool autoApprove = false;
  PendingExamAction? pendingAction;
  DateTime? _lastAutoAdvanceAt;

  QuizQuestion? get currentQuestion {
    final att = attempt;
    if (att == null || att.questions.isEmpty) return null;
    final idx = currentIdx.clamp(0, att.questions.length - 1);
    return att.questions[idx];
  }

  void setActiveAccount(String accountId, String accountLabel) {
    activeAccountId = accountId;
    activeAccountLabel = accountLabel;
    if (!attemptActive) {
      if (viewMode == ExamViewMode.rules || viewMode == ExamViewMode.result) {
        viewMode = ExamViewMode.list;
      }
      final list = quizzes;
      listStatusText = list.isNotEmpty
          ? '✓ ${toPersianDigits(list.length)} آزمون برای «$activeAccountLabel» بارگذاری شده است.'
          : 'برای مشاهده آزمون‌های حساب «$activeAccountLabel»، روی «بروزرسانی آزمون‌ها» بزنید.';
    }
    notifyListeners();
  }

  void removeAccount(String accountId) {
    _quizzesByAccount.remove(accountId);
    notifyListeners();
  }

  Future<void> scanQuizzes({
    required VadanaClient? vadanaClient,
    required List<CourseInfo> courses,
    required String termUrl,
    required String username,
    required String password,
    required void Function(VadanaClient client, List<CourseInfo> refreshed) onVadanaSync,
  }) async {
    if (isScanning) return;
    if (courses.isEmpty && (termUrl.isEmpty || username.isEmpty || password.isEmpty)) {
      listStatusText = '⚠ ابتدا برای حساب «$activeAccountLabel» از تب «اتوماسیون» وارد وادانا شوید.';
      notifyListeners();
      return;
    }

    final targetAccId = activeAccountId;
    final targetAccLbl = activeAccountLabel;
    isScanning = true;
    listStatusText = 'در حال بررسی دروس «$targetAccLbl» برای پیدا کردن آزمون‌ها...';
    notifyListeners();

    try {
      var vc = vadanaClient;
      var scanCourses = List<CourseInfo>.from(courses);
      if (vc == null || !vc.loggedIn || vc.baseUrl.isEmpty) {
        if (termUrl.isEmpty || username.isEmpty || password.isEmpty) {
          throw Exception('ابتدا از تب «اتوماسیون» وارد سامانه وادانا شوید.');
        }
        vc = VadanaClient();
        final loginRes = await vc.login(termUrl, username, password);
        scanCourses = loginRes.courses;
        onVadanaSync(vc, scanCourses);
      }

      ({List<QuizInfo> quizzes, List<String> warnings}) res;
      try {
        res = await quizApi.scanCourseQuizzes(vc, scanCourses);
      } catch (e) {
        if (!e.toString().contains('SESSION_EXPIRED')) rethrow;
        if (termUrl.isEmpty || username.isEmpty || password.isEmpty) {
          throw Exception('نشست وادانا منقضی شده؛ از تب اتوماسیون دوباره وارد شوید.');
        }
        vc = VadanaClient();
        final loginRes = await vc.login(termUrl, username, password);
        scanCourses = loginRes.courses;
        onVadanaSync(vc, scanCourses);
        res = await quizApi.scanCourseQuizzes(vc, scanCourses);
      }

      _quizzesByAccount[targetAccId] = res.quizzes;
      if (targetAccId == activeAccountId) {
        var msg = res.quizzes.isNotEmpty
            ? '✓ ${toPersianDigits(res.quizzes.length)} آزمون برای «$targetAccLbl» پیدا شد.'
            : 'در حال حاضر آزمونی برای «$targetAccLbl» ثبت نشده است.';
        if (res.warnings.isNotEmpty) {
          msg += ' (${toPersianDigits(res.warnings.length)} هشدار)';
        }
        listStatusText = msg;
      }
    } catch (e) {
      listStatusText = 'خطا در دریافت آزمون‌ها: $e';
    } finally {
      isScanning = false;
      notifyListeners();
    }
  }

  Future<String?> openQuizRules({
    required QuizInfo quiz,
    required VadanaClient? vadanaClient,
    required String termUrl,
    required String username,
    required String password,
    required void Function(VadanaClient client) onVadanaSync,
  }) async {
    if (isLoadingRules) return null;
    isLoadingRules = true;
    rulesErrorText = '';
    listStatusText = 'در حال دریافت شرایط و قوانین «${quiz.title}» (بدون شروع آزمون)...';
    notifyListeners();

    try {
      var vc = vadanaClient;
      if (vc == null || !vc.loggedIn || vc.baseUrl.isEmpty) {
        if (termUrl.isEmpty || username.isEmpty || password.isEmpty) {
          throw Exception('ابتدا از تب «اتوماسیون» وارد وادانا شوید.');
        }
        vc = VadanaClient();
        await vc.login(termUrl, username, password);
      }

      QuizSessionInfo info;
      try {
        info = await quizApi.loadQuizDetails(vc, quiz);
      } catch (e) {
        if (!e.toString().contains('SESSION_EXPIRED')) rethrow;
        vc = VadanaClient();
        await vc.login(termUrl, username, password);
        info = await quizApi.loadQuizDetails(vc, quiz);
      }

      onVadanaSync(vc);
      sessionInfo = info;
      viewMode = ExamViewMode.rules;
      listStatusText = '✓ قوانین «${info.examTitle}» دریافت شد.';
      return null;
    } catch (e) {
      final err = '$e';
      listStatusText = 'خطا در دریافت اطلاعات آزمون: $err';
      return err;
    } finally {
      isLoadingRules = false;
      notifyListeners();
    }
  }

  void backToList() {
    if (attemptActive) return;
    viewMode = ExamViewMode.list;
    notifyListeners();
  }

  Future<void> startConfirmedAttempt() async {
    final sInfo = sessionInfo;
    if (sInfo == null || isStarting) return;
    isStarting = true;
    rulesErrorText = '';
    notifyListeners();

    try {
      final state = await quizApi.startAttempt(sInfo.appToken);
      loadAttemptState(state, accountId: activeAccountId, accountLabel: activeAccountLabel);
    } catch (e) {
      final msg = '$e';
      if (msg.contains('EXAM_COMPLETED')) {
        rulesErrorText = 'شما قبلاً این آزمون را تکمیل کرده‌اید و فرصت مجدد وجود ندارد.';
      } else if (msg.contains('QUIZ_UNAUTHORIZED')) {
        rulesErrorText = 'نشست آزمون منقضی شده است؛ به لیست برگشته و دوباره وارد شوید.';
      } else {
        rulesErrorText = 'خطا در شروع آزمون: $msg';
      }
    } finally {
      isStarting = false;
      notifyListeners();
    }
  }

  /// Exposed cleanly for both production start and unit tests!
  void loadAttemptState(
    QuizAttemptState state, {
    String accountId = 'acc_1',
    String accountLabel = 'اکانت ۱',
    bool startTimer = true,
  }) {
    attempt = state;
    attemptActive = true;
    _attemptAccountId = accountId;
    _attemptAccountLabel = accountLabel;
    _autoSubmitting = false;
    pendingAction = null;
    _lastAutoAdvanceAt = null;
    allowGeminiControl = false;
    autoApprove = false;
    sequence = state.currentSequence;
    answers.clear();
    syncedQids.clear();

    for (final entry in state.savedAnswers.entries) {
      answers[entry.key] = {
        'question_id': entry.key,
        'selected_id': entry.value,
        'sequence': state.currentSequence,
        'finalized': true,
      };
      syncedQids.add(entry.key);
    }

    final answeredIndices = <int>[];
    for (var i = 0; i < state.questions.length; i++) {
      if (state.savedAnswers.containsKey(state.questions[i].id)) {
        answeredIndices.add(i);
      }
    }
    if (answeredIndices.isNotEmpty) {
      currentIdx = (answeredIndices.last + 1).clamp(0, (state.questions.length - 1).clamp(0, 9999));
    } else {
      currentIdx = 0;
    }

    _attemptTotalSecs = state.remainingTimeSeconds;
    remainingSeconds = state.remainingTimeSeconds;
    _endDeadline = DateTime.now().add(Duration(seconds: state.remainingTimeSeconds));
    saveStatusText = 'آماده پاسخ‌دهی';
    viewMode = ExamViewMode.inExam;

    _countdownTimer?.cancel();
    if (startTimer) {
      _countdownTimer = Timer.periodic(const Duration(seconds: 1), (_) => _onTimerTick());
    }
    _ensureCurrentImageLoaded();
    notifyListeners();
  }

  void _onTimerTick() {
    if (!attemptActive || _endDeadline == null) return;
    final rem = _endDeadline!.difference(DateTime.now()).inSeconds;
    remainingSeconds = rem < 0 ? 0 : rem;
    if (remainingSeconds <= 1 && !_autoSubmitting) {
      _autoSubmitting = true;
      _finalizeCurrent();
      submitExam();
    }
    notifyListeners();
  }

  Future<void> _ensureCurrentImageLoaded() async {
    final q = currentQuestion;
    if (q == null || q.imageUrl.isEmpty) {
      loadingImage = false;
      imageError = '';
      return;
    }
    if (imageCache.containsKey(q.imageUrl)) {
      loadingImage = false;
      imageError = '';
      return;
    }
    loadingImage = true;
    imageError = '';
    notifyListeners();
    try {
      final bytes = await quizApi.fetchMediaBytes(q.imageUrl);
      if (bytes.isNotEmpty) {
        imageCache[q.imageUrl] = bytes;
      } else {
        imageError = 'تصویر سؤال خالی بود.';
      }
    } catch (e) {
      imageError = 'خطا در دریافت تصویر سؤال: $e';
    } finally {
      loadingImage = false;
      notifyListeners();
    }
  }

  Uint8List? getEmbeddedQuestionImageBytes() {
    final q = currentQuestion;
    if (!attemptActive || q == null || q.imageUrl.isEmpty) return null;
    final cached = imageCache[q.imageUrl];
    if (cached != null && cached.isNotEmpty) return cached;
    if (q.imageUrl.startsWith('data:image/') && q.imageUrl.contains(';base64,')) {
      try {
        final raw = base64Decode(q.imageUrl.split(';base64,').last);
        imageCache[q.imageUrl] = raw;
        return raw;
      } catch (_) {}
    }
    return null;
  }

  void selectOptionManually(String qId, String optId) {
    _selectOptionInternal(qId, optId, clearPending: true);
  }

  void _selectOptionInternal(String qId, String optId, {bool clearPending = true}) {
    if (clearPending && pendingAction != null) {
      pendingAction = null;
    }
    final existing = answers[qId];
    final seq = (existing?['sequence'] as int?) ?? (sequence + 1);
    answers[qId] = {
      'question_id': qId,
      'selected_id': optId,
      'sequence': seq,
      'finalized': existing?['finalized'] == true,
    };
    syncedQids.remove(qId);
    notifyListeners();
  }

  void clearCurrentAnswer({bool clearPending = true}) {
    final q = currentQuestion;
    if (q == null) return;
    if (clearPending && pendingAction != null) pendingAction = null;
    if (answers.containsKey(q.id)) {
      answers[q.id]!['selected_id'] = null;
      syncedQids.remove(q.id);
    }
    notifyListeners();
  }

  void _finalizeCurrent() {
    final q = currentQuestion;
    if (q == null) return;
    final rec = answers[q.id];
    if (rec == null) {
      sequence += 1;
      answers[q.id] = {
        'question_id': q.id,
        'selected_id': null,
        'sequence': sequence,
        'finalized': true,
      };
    } else if (rec['finalized'] != true) {
      sequence += 1;
      rec['sequence'] = sequence;
      rec['finalized'] = true;
    }
  }

  Future<void> _flushUnsyncedAnswers() async {
    final sInfo = sessionInfo;
    if (sInfo == null) return;
    final pending = answers.entries
        .where((e) => e.value['finalized'] == true && !syncedQids.contains(e.key))
        .map((e) => e.value)
        .toList();
    if (pending.isEmpty) return;
    pending.sort((a, b) => ((a['sequence'] as int?) ?? 0).compareTo((b['sequence'] as int?) ?? 0));

    saveStatusText = 'در حال ذخیره پاسخ‌ها...';
    notifyListeners();
    try {
      await quizApi.saveBatch(sInfo.appToken, pending);
      for (final p in pending) {
        syncedQids.add(p['question_id'].toString());
      }
      saveStatusText = '✓ ذخیره شد';
    } catch (_) {
      saveStatusText = '⚠ خطا در ذخیره (در ارسال نهایی ارسال می‌شود)';
    }
    notifyListeners();
  }

  void goPrevQuestion() {
    final att = attempt;
    if (att == null || !att.allowBacktracking || currentIdx <= 0) return;
    pendingAction = null;
    currentIdx -= 1;
    viewMode = ExamViewMode.inExam;
    _ensureCurrentImageLoaded();
    notifyListeners();
  }

  void goNextOrReview() {
    final att = attempt;
    if (att == null) return;
    pendingAction = null;
    _finalizeCurrent();
    _flushUnsyncedAnswers();
    if (currentIdx >= att.questions.length - 1) {
      viewMode = ExamViewMode.review;
    } else {
      currentIdx += 1;
      viewMode = ExamViewMode.inExam;
      _ensureCurrentImageLoaded();
    }
    notifyListeners();
  }

  void backFromReviewToExam() {
    if (attempt?.allowBacktracking == true) {
      viewMode = ExamViewMode.inExam;
      notifyListeners();
    }
  }

  Future<void> submitExam() async {
    final sInfo = sessionInfo;
    final att = attempt;
    if (sInfo == null || att == null || isSubmitting) return;
    isSubmitting = true;
    notifyListeners();

    try {
      _finalizeCurrent();
      final msg = await quizApi.finishAttempt(
        sInfo.appToken,
        sequence,
        answers.values.toList(),
      );
      _countdownTimer?.cancel();
      final wasActive = attemptActive;
      attemptActive = false;
      pendingAction = null;
      allowGeminiControl = false;
      autoApprove = false;

      if (wasActive) {
        final remLeft = _endDeadline == null
            ? 0
            : _endDeadline!.difference(DateTime.now()).inSeconds.clamp(0, _attemptTotalSecs);
        final usedSecs = (_attemptTotalSecs - remLeft).clamp(0, 86400);
        final items = att.questions.map((q) {
          final selId = (answers[q.id]?['selected_id'] ?? '').toString();
          final selTxt = q.options.where((o) => o.id == selId).firstOrNull?.text ?? '';
          return <String, dynamic>{
            'number': q.number,
            'question_id': q.id,
            'title': q.title,
            'selected_option_id': selId,
            'selected_option_text': selTxt,
            'options': q.options.map((o) => o.toJson()).toList(),
          };
        }).toList();
        lastCompletedExamTitle = sInfo.examTitle;
        historyRepo.recordCompletedAttempt(
          examId: sInfo.examId,
          examTitle: sInfo.examTitle,
          courseId: sInfo.quiz.courseId,
          courseTitle: sInfo.quiz.courseTitle,
          durationMinutes: sInfo.durationMinutes,
          timeUsedSeconds: usedSecs,
          serverMessage: msg,
          items: items,
          iranNow: iranNowGetter(),
          accountId: _attemptAccountId.isEmpty ? activeAccountId : _attemptAccountId,
          accountLabel: _attemptAccountLabel.isEmpty ? activeAccountLabel : _attemptAccountLabel,
        );
      }

      finishResultMessage = msg.isEmpty ? 'آزمون با موفقیت ثبت شد.' : msg;
      viewMode = ExamViewMode.result;
    } catch (e) {
      saveStatusText = 'خطا در ثبت نهایی: $e';
    } finally {
      isSubmitting = false;
      notifyListeners();
    }
  }

  // ---------------------------------------------------------------------------
  // Gemini Control Toggles, Text-First Extraction & Safety Guards
  // ---------------------------------------------------------------------------

  void setGeminiAnswerControl(bool enabled) {
    allowGeminiControl = enabled;
    if (!enabled) {
      autoApprove = false;
      pendingAction = null;
    }
    notifyListeners();
  }

  void setAutoApprove(bool enabled) {
    autoApprove = enabled;
    if (enabled && !allowGeminiControl) {
      allowGeminiControl = true;
    }
    if (enabled && pendingAction != null) {
      resolvePendingGeminiAction(true, source: 'auto_approve');
      return;
    }
    notifyListeners();
  }

  String getGeminiControlStatusNotice() {
    if (!attemptActive || attempt == null) return '';
    final lines = <String>[];
    if (allowGeminiControl) {
      if (autoApprove) {
        lines.add(
          '• گزینه «اجازه انتخاب جمنای» روشن است: پس از تعیین پاسخ صحیح، ابزار '
          'select_exam_option را همراه با question_number سؤال فعلی و option_number گزینه صحیح صدا بزن.',
        );
      } else {
        lines.add(
          '• گزینه «اجازه انتخاب جمنای» روشن است: پس از تعیین پاسخ صحیح، ابزار '
          'select_exam_option را همراه با question_number و option_number صدا بزن تا درخواست انتخاب '
          'برای تأیید کاربر روی صفحه نمایش داده شود (بدون تأیید بعدی کاربر confirm_exam_action را صدا نزن).',
        );
      }
    }
    if (autoApprove) {
      lines.add(
        '• گزینه «Auto Approve» روشن است: بلافاصله پس از صدا زدن select_exam_option، گزینه بدون نیاز '
        'به تأیید دستی انتخاب و ذخیره می‌شود و به‌صورت خودکار به سؤال بعدی منتقل می‌شوید؛ '
        'پس از ثبت خودکار حتماً در انتهای پاسخت بگو «رفتیم سؤال بعدی» (و برای آخرین سؤال «رفتیم صفحه مرور»)، '
        'هرگز پس از آن navigate_exam_question("next") را صدا نزن و متن سؤال بعدی را که در '
        'پاسخ ابزار برمی‌گردد دقیق بخوان و پاسخ بده.',
      );
    }
    if (lines.isEmpty) return '';
    return '[وضعیت فعال کنترل آزمون:\n${lines.join('\n')}]';
  }

  Map<String, dynamic>? getCurrentQuestionPayload() {
    final q = currentQuestion;
    final att = attempt;
    if (!attemptActive || att == null || q == null) return null;
    final selId = (answers[q.id]?['selected_id'] ?? '').toString();
    final cleanTitle = q.imageUrl.isNotEmpty ? stripImgTags(q.title) : q.title.trim();
    return {
      'question_number': q.number,
      'total_questions': att.questions.length,
      'question_id': q.id,
      'question_title': cleanTitle,
      'has_image': q.imageUrl.isNotEmpty,
      'options': [
        for (var i = 0; i < q.options.length; i++)
          {
            'number': i + 1,
            'id': q.options[i].id,
            'text': q.options[i].text,
            'selected': q.options[i].id == selId,
          },
      ],
    };
  }

  String formatCurrentQuestionContext() {
    final payload = getCurrentQuestionPayload();
    if (payload == null) return '';
    final sb = StringBuffer()
      ..writeln('سؤال ${payload['question_number']} از ${payload['total_questions']}:')
      ..writeln(payload['question_title'])
      ..writeln('گزینه‌ها:');
    for (final opt in (payload['options'] as List)) {
      sb.writeln('${opt['number']}. ${opt['text']}');
    }
    if (payload['has_image'] == true) {
      sb.writeln('(این سؤال تصویر پیوست دارد؛ در صورت نیاز تصویر پیوست را نیز بررسی کن.)');
    }
    return sb.toString().trim();
  }

  String buildCurrentQuestionPrompt({bool includeInstruction = true}) {
    final ctx = formatCurrentQuestionContext();
    if (ctx.isEmpty) return '';
    final parts = <String>[];
    if (includeInstruction) {
      parts.add(
        'متن سؤال فعلی آزمون و گزینه‌های آن استخراج و برای تو ارسال شد. '
        'ابتدا در ذهن خود (بی‌صدا) متن کامل سؤال و تک‌تک گزینه‌ها را دقیق بررسی و بازبینی کن تا ۱۰۰٪ مطمئن شوی، '
        'سپس خیلی کوتاه فقط شماره و متن گزینه صحیح را بگو (بدون توضیح اضافه) و عملیات لازم را انجام بده.',
      );
    }
    parts.add(ctx);
    final notice = getGeminiControlStatusNotice();
    if (notice.isNotEmpty) parts.add(notice);
    return parts.join('\n\n');
  }

  Map<String, dynamic> getObserverStatus() {
    final viewName = switch (viewMode) {
      ExamViewMode.list => 'quiz_list',
      ExamViewMode.rules => 'rules',
      ExamViewMode.inExam => 'in_exam',
      ExamViewMode.review => 'review',
      ExamViewMode.result => 'result',
    };
    final att = attempt;
    if (!attemptActive || att == null) {
      return {
        'active_exam_in_progress': false,
        'current_view': viewName,
        'selected_exam_title': sessionInfo?.examTitle ?? '',
        'selected_course_title': sessionInfo?.quiz.courseTitle ?? '',
        'duration_minutes': sessionInfo?.durationMinutes ?? 0,
        'total_questions': sessionInfo?.totalQuestions ?? 0,
      };
    }

    final answeredNums = <int>[];
    final unansweredNums = <int>[];
    for (final q in att.questions) {
      final sel = (answers[q.id]?['selected_id'] ?? '').toString().trim();
      if (sel.isNotEmpty) {
        answeredNums.add(q.number);
      } else {
        unansweredNums.add(q.number);
      }
    }

    final q = currentQuestion;
    final status = <String, dynamic>{
      'active_exam_in_progress': true,
      'current_view': viewName,
      'exam_title': sessionInfo?.examTitle ?? '',
      'course_title': sessionInfo?.quiz.courseTitle ?? '',
      'remaining_time_seconds': remainingSeconds,
      'remaining_time_formatted': formatCountdown(remainingSeconds),
      'total_questions': att.questions.length,
      'current_question_number': q?.number ?? 0,
      'answered_count': answeredNums.length,
      'unanswered_count': unansweredNums.length,
      'unanswered_question_numbers': unansweredNums,
      'allow_backtracking': att.allowBacktracking,
      'synced_answers_count': syncedQids.length,
      'gemini_answer_control_enabled': allowGeminiControl,
      'gemini_auto_approve_enabled': autoApprove,
      'has_pending_gemini_action': pendingAction != null,
    };

    if (q != null) {
      final cleanTitle = q.imageUrl.isNotEmpty ? stripImgTags(q.title) : q.title.trim();
      final selId = (answers[q.id]?['selected_id'] ?? '').toString();
      status['current_question_title'] = cleanTitle;
      status['current_question_has_image'] = q.imageUrl.isNotEmpty;
      status['current_question_options'] = [
        for (var i = 0; i < q.options.length; i++)
          {
            'number': i + 1,
            'id': q.options[i].id,
            'text': q.options[i].text,
            'selected': q.options[i].id == selId,
          },
      ];
      status['current_question_prompt'] = buildCurrentQuestionPrompt(includeInstruction: false);
    }

    final notice = getGeminiControlStatusNotice();
    if (notice.isNotEmpty) status['control_status_notice'] = notice;
    return status;
  }

  Map<String, dynamic> requestGeminiExamOption({
    int? questionNumber,
    int? optionNumber,
    String optionId = '',
    String optionText = '',
    bool saveOption = true,
    bool? goNext,
    bool clearSelection = false,
    String reason = '',
  }) {
    final att = attempt;
    if (!attemptActive || att == null || att.questions.isEmpty) {
      return {'ok': false, 'error': 'هیچ آزمون فعالی در حال اجرا نیست.'};
    }
    if (!allowGeminiControl) {
      return {
        'ok': false,
        'permission_required': true,
        'error':
            'دسترسی انتخاب و ثبت گزینه برای دستیار جمنای خاموش است. از کاربر بخواه ابتدا دکمه «اجازه انتخاب جمنای» را روشن کند.',
      };
    }
    if (viewMode != ExamViewMode.inExam) {
      viewMode = ExamViewMode.inExam;
    }

    final q = att.questions[currentIdx];
    final cleanTitle = q.imageUrl.isNotEmpty ? stripImgTags(q.title) : q.title.trim();

    // 1. Stale question_number lock
    if (questionNumber != null && questionNumber > 0 && questionNumber != q.number) {
      final err = <String, dynamic>{
        'ok': false,
        'stale_question': true,
        'error':
            'شماره سؤال ارسالی ($questionNumber) با سؤال فعال فعلی روی صفحه (${q.number}) مطابقت ندارد. '
            'لطفاً ابتدا سؤال فعال فعلی زیر را دقیق بخوان و سپس گزینه صحیح همین سؤال را انتخاب کن.',
        'current_question_number': q.number,
        'current_question_title': cleanTitle,
        'current_question_has_image': q.imageUrl.isNotEmpty,
        'current_question_options': [
          for (var i = 0; i < q.options.length; i++)
            {'number': i + 1, 'id': q.options[i].id, 'text': q.options[i].text},
        ],
        'current_question_prompt': buildCurrentQuestionPrompt(includeInstruction: false),
      };
      final notice = getGeminiControlStatusNotice();
      if (notice.isNotEmpty) err['control_status_notice'] = notice;
      return err;
    }

    // 2. Rapid duplicate unnumbered call guard (<750ms after auto-advance)
    if (questionNumber == null &&
        autoApprove &&
        _lastAutoAdvanceAt != null &&
        DateTime.now().difference(_lastAutoAdvanceAt!).inMilliseconds < 750) {
      final dup = <String, dynamic>{
        'ok': false,
        'duplicate_rapid_call': true,
        'error':
            'بلافاصله پس از انتقال خودکار به سؤال ${q.number} درخواست تکراری بدون question_number دریافت شد و متوقف گردید. '
            'ابتدا سؤال فعلی زیر را دقیق بخوان و سپس select_exam_option را با question_number=${q.number} صدا بزن.',
        'current_question_number': q.number,
        'current_question_title': cleanTitle,
        'current_question_has_image': q.imageUrl.isNotEmpty,
        'current_question_options': [
          for (var i = 0; i < q.options.length; i++)
            {'number': i + 1, 'id': q.options[i].id, 'text': q.options[i].text},
        ],
        'current_question_prompt': buildCurrentQuestionPrompt(includeInstruction: false),
      };
      final notice = getGeminiControlStatusNotice();
      if (notice.isNotEmpty) dup['control_status_notice'] = notice;
      return dup;
    }

    final reqId = DateTime.now().microsecondsSinceEpoch.toRadixString(36);
    if (clearSelection || optionNumber == 0) {
      pendingAction = PendingExamAction(
        requestId: reqId,
        action: 'clear',
        questionId: q.id,
        questionNumber: q.number,
        saveOption: false,
        goNext: false,
        reason: reason.trim(),
      );
      if (autoApprove) {
        final res = resolvePendingGeminiAction(true, requestId: reqId, source: 'auto_approve');
        res['auto_approved'] = true;
        return res;
      }
      notifyListeners();
      return {
        'ok': true,
        'status': 'awaiting_user_confirmation',
        'request_id': reqId,
        'question_number': q.number,
        'action': 'clear',
        'message': 'درخواست پاک کردن گزینه روی صفحه نمایش داده شد. منتظر تأیید کاربر بمان.',
      };
    }

    var chosenIdx = -1;
    QuizOption? chosenOpt;
    if (optionId.trim().isNotEmpty) {
      for (var i = 0; i < q.options.length; i++) {
        if (q.options[i].id == optionId.trim()) {
          chosenIdx = i;
          chosenOpt = q.options[i];
          break;
        }
      }
    }
    if (chosenOpt == null && optionNumber != null && optionNumber >= 1 && optionNumber <= q.options.length) {
      chosenIdx = optionNumber - 1;
      chosenOpt = q.options[chosenIdx];
    }
    if (chosenOpt == null && optionText.trim().isNotEmpty) {
      final needle = optionText.trim().toLowerCase();
      for (var i = 0; i < q.options.length; i++) {
        if (q.options[i].text.trim().toLowerCase() == needle) {
          chosenIdx = i;
          chosenOpt = q.options[i];
          break;
        }
      }
      if (chosenOpt == null) {
        for (var i = 0; i < q.options.length; i++) {
          if (q.options[i].text.trim().toLowerCase().contains(needle)) {
            chosenIdx = i;
            chosenOpt = q.options[i];
            break;
          }
        }
      }
    }

    if (chosenOpt == null) {
      return {
        'ok': false,
        'error': 'گزینه مورد نظر در سؤال ${q.number} پیدا نشد.',
        'available_options': [
          for (var i = 0; i < q.options.length; i++)
            {'number': i + 1, 'id': q.options[i].id, 'text': q.options[i].text},
        ],
      };
    }

    final effectiveGoNext = goNext ?? autoApprove;
    pendingAction = PendingExamAction(
      requestId: reqId,
      action: 'select',
      questionId: q.id,
      questionNumber: q.number,
      optionId: chosenOpt.id,
      optionNumber: chosenIdx + 1,
      optionText: chosenOpt.text,
      saveOption: saveOption || effectiveGoNext,
      goNext: effectiveGoNext,
      reason: reason.trim(),
    );

    if (autoApprove) {
      final res = resolvePendingGeminiAction(true, requestId: reqId, source: 'auto_approve');
      res['auto_approved'] = true;
      return res;
    }

    notifyListeners();
    return {
      'ok': true,
      'status': 'awaiting_user_confirmation',
      'request_id': reqId,
      'question_number': q.number,
      'option_number': chosenIdx + 1,
      'option_id': chosenOpt.id,
      'option_text': chosenOpt.text,
      'save_option': saveOption || effectiveGoNext,
      'go_next': effectiveGoNext,
      'message':
          'پیشنهاد انتخاب گزینه ${chosenIdx + 1} («${chosenOpt.text}») روی صفحه آزمون برای تأیید کاربر نمایش داده شد. '
          'کوتاه به کاربر بگو و منتظر تأیید او بمان؛ بدون تأیید کاربر هرگز confirm_exam_action را صدا نزن.',
    };
  }

  Map<String, dynamic> requestGeminiExamNavigation({
    required String direction,
    int? questionNumber,
    bool allowSkipUnanswered = false,
    String reason = '',
  }) {
    final att = attempt;
    if (!attemptActive || att == null || att.questions.isEmpty) {
      return {'ok': false, 'error': 'هیچ آزمون فعالی در حال اجرا نیست.'};
    }
    if (!allowGeminiControl) {
      return {
        'ok': false,
        'permission_required': true,
        'error': 'دسترسی کنترل آزمون برای جمنای خاموش است.',
      };
    }
    final d = direction.trim().toLowerCase();
    if (!const {'next', 'prev', 'review'}.contains(d)) {
      return {'ok': false, 'error': 'جهت نامعتبر است؛ از next، prev یا review استفاده کن.'};
    }
    if (d == 'prev') {
      if (!att.allowBacktracking) {
        return {'ok': false, 'error': 'بازگشت به سؤال قبلی در این آزمون مجاز نیست.'};
      }
      if (currentIdx <= 0) {
        return {'ok': false, 'error': 'هم‌اکنون روی سؤال اول هستید.'};
      }
    }

    final q = att.questions[currentIdx];
    final cleanTitle = q.imageUrl.isNotEmpty ? stripImgTags(q.title) : q.title.trim();

    if (questionNumber != null && questionNumber > 0 && questionNumber != q.number) {
      return {
        'ok': false,
        'stale_question': true,
        'error':
            'شماره سؤال ارسالی ($questionNumber) با سؤال فعال فعلی (${q.number}) مطابقت ندارد؛ جابه‌جایی متوقف شد.',
        'current_question_number': q.number,
        'current_question_title': cleanTitle,
        'current_question_options': [
          for (var i = 0; i < q.options.length; i++)
            {'number': i + 1, 'id': q.options[i].id, 'text': q.options[i].text},
        ],
        'current_question_prompt': buildCurrentQuestionPrompt(includeInstruction: false),
      };
    }

    final curSel = (answers[q.id]?['selected_id'] ?? '').toString().trim();
    final isUnansweredForward = (d == 'next' || d == 'review') && curSel.isEmpty;
    if (isUnansweredForward && !allowSkipUnanswered) {
      final skipRes = <String, dynamic>{
        'ok': false,
        'skipped_prevented': true,
        'error':
            'سؤال ${q.number} هنوز بدون پاسخ است و برای جلوگیری از رد شدن تصادفی سؤال، انتقال متوقف شد! '
            'در حالت Auto Approve ابزار select_exam_option خودش پس از ثبت گزینه به سؤال بعدی می‌رود و نیازی به navigate_exam_question نیست. '
            'ابتدا سؤال ${q.number} را بخوان و با select_exam_option(question_number=${q.number}, option_number=...) پاسخ بده.',
        'current_question_number': q.number,
        'current_question_title': cleanTitle,
        'current_question_has_image': q.imageUrl.isNotEmpty,
        'current_question_options': [
          for (var i = 0; i < q.options.length; i++)
            {'number': i + 1, 'id': q.options[i].id, 'text': q.options[i].text},
        ],
        'current_question_prompt': buildCurrentQuestionPrompt(includeInstruction: false),
      };
      final notice = getGeminiControlStatusNotice();
      if (notice.isNotEmpty) skipRes['control_status_notice'] = notice;
      return skipRes;
    }

    final reqId = DateTime.now().microsecondsSinceEpoch.toRadixString(36);
    pendingAction = PendingExamAction(
      requestId: reqId,
      action: 'navigate',
      direction: d,
      questionId: q.id,
      questionNumber: q.number,
      saveOption: d == 'next' || d == 'review',
      goNext: d == 'next',
      reason: reason.trim(),
    );

    if (autoApprove && !isUnansweredForward) {
      final res = resolvePendingGeminiAction(true, requestId: reqId, source: 'auto_approve');
      res['auto_approved'] = true;
      return res;
    }

    notifyListeners();
    return {
      'ok': true,
      'status': 'awaiting_user_confirmation',
      'request_id': reqId,
      'direction': d,
      'question_number': q.number,
      'message': 'درخواست جابه‌جایی سؤال برای تأیید کاربر نمایش داده شد.',
    };
  }

  Map<String, dynamic> resolvePendingGeminiAction(
    bool approve, {
    String requestId = '',
    String source = 'gemini',
  }) {
    final act = pendingAction;
    if (act == null) {
      return {'ok': false, 'error': 'درخواست در انتظار تأییدی وجود ندارد.'};
    }
    if (requestId.trim().isNotEmpty && requestId.trim() != act.requestId) {
      return {'ok': false, 'error': 'شناسه درخواست با درخواست فعال مطابقت ندارد.'};
    }

    if (!approve) {
      pendingAction = null;
      notifyListeners();
      if (source == 'ui') {
        onActionNotice?.call('✕ درخواست پیشنهادی دستیار جمنای توسط کاربر رد شد.');
      }
      return {'ok': true, 'status': 'rejected', 'message': 'درخواست توسط کاربر رد و لغو شد.'};
    }

    final att = attempt;
    if (!attemptActive || att == null || att.questions.isEmpty) {
      pendingAction = null;
      notifyListeners();
      return {'ok': false, 'error': 'آزمون فعال نیست.'};
    }
    if (!allowGeminiControl) {
      pendingAction = null;
      notifyListeners();
      return {'ok': false, 'permission_required': true, 'error': 'دسترسی انتخاب گزینه خاموش است.'};
    }

    final q = att.questions[currentIdx];
    if (act.questionId != q.id) {
      pendingAction = null;
      notifyListeners();
      return {'ok': false, 'error': 'سؤال فعلی تغییر کرده است؛ مجدداً درخواست دهید.'};
    }

    pendingAction = null;

    if (act.action == 'select') {
      if (act.optionId.isEmpty) {
        notifyListeners();
        return {'ok': false, 'error': 'شناسه گزینه برای سؤال ${q.number} نامعتبر است.'};
      }
      _selectOptionInternal(q.id, act.optionId, clearPending: false);
      final savedVal = (answers[q.id]?['selected_id'] ?? '').toString().trim();
      if (savedVal != act.optionId) {
        return {'ok': false, 'error': 'ثبت گزینه تأیید نشد؛ انتقال به سؤال بعد متوقف شد.'};
      }

      var savedToServer = false;
      var movedNext = false;
      if (act.goNext) {
        goNextOrReview();
        _lastAutoAdvanceAt = DateTime.now();
        savedToServer = true;
        movedNext = true;
      } else if (act.saveOption) {
        _finalizeCurrent();
        _flushUnsyncedAnswers();
        savedToServer = true;
      }

      final prefix = source == 'auto_approve' ? '⚡ Auto Approve: ' : '✓ با تأیید کاربر، ';
      var summary = '$prefixگزینه ${toPersianDigits(act.optionNumber)} سؤال ${toPersianDigits(q.number)}';
      if (movedNext) {
        summary += ' انتخاب، ثبت و به سؤال بعدی منتقل شد.';
      } else if (savedToServer) {
        summary += ' انتخاب و در سرور ثبت شد.';
      } else {
        summary += ' انتخاب شد.';
      }
      if (source == 'ui' || source == 'auto_approve') {
        onActionNotice?.call(summary);
      }

      final newView = viewMode == ExamViewMode.review ? 'review' : 'in_exam';
      final nq = currentQuestion;
      final res = <String, dynamic>{
        'ok': true,
        'status': 'executed',
        'action': 'select',
        'question_number': q.number,
        'option_number': act.optionNumber,
        'option_text': act.optionText,
        'saved_to_server': savedToServer,
        'moved_to_next': movedNext,
        'current_view': newView,
        'current_question_number': nq?.number ?? 0,
      };

      if (movedNext && newView == 'in_exam' && nq != null) {
        final nqTitle = nq.imageUrl.isNotEmpty ? stripImgTags(nq.title) : nq.title.trim();
        res['next_question_title'] = nqTitle;
        res['next_question_has_image'] = nq.imageUrl.isNotEmpty;
        res['next_question_options'] = [
          for (var i = 0; i < nq.options.length; i++)
            {'number': i + 1, 'id': nq.options[i].id, 'text': nq.options[i].text},
        ];
        res['next_question_prompt'] = buildCurrentQuestionPrompt(includeInstruction: false);
        final autoPhrase = (source == 'auto_approve' || autoApprove)
            ? 'حتماً در انتهای پاسخت به کاربر بگو «رفتیم سؤال بعدی». '
            : '';
        res['instruction'] =
            '$autoPhraseبه‌صورت خودکار به سؤال ${nq.number} منتقل شدی؛ هرگز navigate_exam_question("next") را صدا نزن! '
            'ابتدا متن سؤال ${nq.number} را دقیق بررسی کن و سپس با select_exam_option(question_number=${nq.number}, option_number=...) پاسخ بده.';
      } else if (newView == 'review') {
        final unanswered = [
          for (final qq in att.questions)
            if ((answers[qq.id]?['selected_id'] ?? '').toString().trim().isEmpty) qq.number,
        ];
        res['unanswered_question_numbers'] = unanswered;
        if (source == 'auto_approve' || autoApprove) {
          res['instruction'] =
              'آخرین سؤال ثبت شد و وارد صفحه مرور شدیم؛ در انتهای پاسخت بگو «رفتیم صفحه مرور».';
        }
      }
      final notice = getGeminiControlStatusNotice();
      if (notice.isNotEmpty) res['control_status_notice'] = notice;
      notifyListeners();
      return res;
    }

    if (act.action == 'clear') {
      clearCurrentAnswer(clearPending: false);
      return {'ok': true, 'status': 'executed', 'action': 'clear', 'question_number': q.number};
    }

    if (act.action == 'navigate') {
      if (act.direction == 'prev') {
        goPrevQuestion();
      } else if (act.direction == 'review') {
        _finalizeCurrent();
        _flushUnsyncedAnswers();
        viewMode = ExamViewMode.review;
        notifyListeners();
      } else {
        goNextOrReview();
      }
      final newView = viewMode == ExamViewMode.review ? 'review' : 'in_exam';
      final nq = currentQuestion;
      final navRes = <String, dynamic>{
        'ok': true,
        'status': 'executed',
        'action': 'navigate',
        'direction': act.direction,
        'current_view': newView,
        'current_question_number': nq?.number ?? 0,
      };
      if (newView == 'in_exam' && nq != null) {
        final nqTitle = nq.imageUrl.isNotEmpty ? stripImgTags(nq.title) : nq.title.trim();
        navRes['current_question_title'] = nqTitle;
        navRes['current_question_options'] = [
          for (var i = 0; i < nq.options.length; i++)
            {'number': i + 1, 'id': nq.options[i].id, 'text': nq.options[i].text},
        ];
        navRes['current_question_prompt'] = buildCurrentQuestionPrompt(includeInstruction: false);
      }
      final notice = getGeminiControlStatusNotice();
      if (notice.isNotEmpty) navRes['control_status_notice'] = notice;
      return navRes;
    }

    return {'ok': false, 'error': 'نوع درخواست نامعتبر است.'};
  }

  @override
  void dispose() {
    _countdownTimer?.cancel();
    super.dispose();
  }
}
