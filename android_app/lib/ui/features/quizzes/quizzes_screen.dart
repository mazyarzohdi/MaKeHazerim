import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../../domain/services/exam_runner_controller.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screens 4 & 5: Quizzes List/History + Active Exam Runner with Text-First Extraction,
/// 50/50 Gemini Approval Banner, Auto Approve, and Clean Bottom Navigation Bar.
class QuizzesScreen extends StatefulWidget {
  const QuizzesScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onOpenGeminiMiniSheet,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onOpenGeminiMiniSheet;

  @override
  State<QuizzesScreen> createState() => _QuizzesScreenState();
}

class _QuizzesScreenState extends State<QuizzesScreen> {
  int _listSubTab = 0; // 0=آزمون‌های فعال, 1=تاریخچه و تحلیل جمنای

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final ec = c.examController;
    final p = widget.palette;

    return switch (ec.viewMode) {
      ExamViewMode.list => _buildListView(c, ec, p),
      ExamViewMode.rules => _buildRulesView(ec, p),
      ExamViewMode.inExam => _buildActiveExamView(c, ec, p),
      ExamViewMode.review => _buildReviewView(ec, p),
      ExamViewMode.result => _buildResultView(c, ec, p),
    };
  }

  Future<void> _pickAccount(AppController c, AppPalette p) async {
    final chosen = await showFrostedPickerSheet<String>(
      context: context,
      palette: p,
      title: 'انتخاب اکانت برای آزمون‌ها',
      selectedValue: c.activeRuntime.config.id,
      options: [
        for (final rt in c.allRuntimes)
          (
            value: rt.config.id,
            label: rt.config.label,
            subtitle: rt.config.studentName.isNotEmpty ? rt.config.studentName : null,
          ),
      ],
    );
    if (chosen != null) c.switchAccount(chosen);
  }

  // ---------------------------------------------------------------------------
  // Screen 4: Quizzes List & Completed History
  // ---------------------------------------------------------------------------
  Widget _buildListView(AppController c, ExamRunnerController ec, AppPalette p) {
    return Column(
      children: [
        // Clean Purpose-Built Header (exact match to Nano Banana Screen 4)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              BrandLogoBadge(palette: p, size: 38),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'آزمون‌ها',
                  style: TextStyle(color: p.textPrimary, fontSize: 18, fontWeight: FontWeight.w800),
                ),
              ),
              PrimaryGlowButton(
                palette: p,
                label: 'اسکن آزمون‌ها',
                icon: Icons.refresh_rounded,
                fullWidth: false,
                height: 38,
                radius: 999,
                loading: ec.isScanning,
                onPressed: c.scanActiveAccountQuizzes,
              ),
              const SizedBox(width: 8),
              GlassPillButton(
                palette: p,
                label: c.activeRuntime.config.label,
                height: 38,
                onPressed: () => _pickAccount(c, p),
              ),
            ],
          ),
        ),

        // Full-Width Pill Segmented Bar
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: PillSegmentedBar(
            palette: p,
            labels: [
              'آزمون‌های فعال (${toPersianDigits(ec.quizzes.length)})',
              'تاریخچه و تحلیل جمنای (${toPersianDigits(c.quizHistoryRepo.attempts.length)})',
            ],
            selectedIndex: _listSubTab,
            onSelected: (i) => setState(() => _listSubTab = i),
          ),
        ),

        const SizedBox(height: 12),

        Expanded(
          child: _listSubTab == 0
              ? _buildActiveQuizzesList(c, ec, p)
              : _buildHistoryList(c, p),
        ),

        // Subtle Direct Portal Badge at bottom (Screen 4 detail)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 10),
          child: Container(
            width: double.infinity,
            padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 12),
            decoration: BoxDecoration(
              color: p.cardSubtle,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: p.cardBorder),
            ),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(Icons.link_rounded, size: 15, color: p.textMuted),
                const SizedBox(width: 6),
                Flexible(
                  child: Text(
                    'اتصال مستقیم به سامانه quiz.ec.iau.ir',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: p.textMuted, fontSize: 11.5),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildActiveQuizzesList(AppController c, ExamRunnerController ec, AppPalette p) {
    if (ec.quizzes.isEmpty) {
      return Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: GlassCard(
            palette: p,
            padding: const EdgeInsets.all(22),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Container(
                  width: 58,
                  height: 58,
                  decoration: BoxDecoration(
                    color: p.accentBg,
                    shape: BoxShape.circle,
                    border: Border.all(color: p.accentBorder),
                  ),
                  child: Icon(Icons.assignment_rounded, size: 28, color: p.accent),
                ),
                const SizedBox(height: 12),
                Text(
                  'آزمونی بارگذاری نشده است',
                  style: TextStyle(color: p.textPrimary, fontSize: 15, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 6),
                Text(
                  ec.listStatusText,
                  textAlign: TextAlign.center,
                  style: TextStyle(color: p.textSecondary, fontSize: 12.5, height: 1.5),
                ),
                const SizedBox(height: 16),
                Row(
                  children: [
                    Expanded(
                      child: PrimaryGlowButton(
                        palette: p,
                        height: 44,
                        label: 'اسکن آزمون‌ها',
                        icon: Icons.refresh_rounded,
                        loading: ec.isScanning,
                        onPressed: c.scanActiveAccountQuizzes,
                      ),
                    ),
                    const SizedBox(width: 8),
                    GlassPillButton(
                      palette: p,
                      height: 44,
                      label: 'ورود وادانا',
                      onPressed: () => c.selectTab(2),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      );
    }

    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
      itemCount: ec.quizzes.length,
      itemBuilder: (ctx, i) {
        final q = ec.quizzes[i];
        final isPrimary = q.kind == 'zabanquiz';
        return Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: GlassCard(
            palette: p,
            glow: isPrimary && i == 0,
            padding: const EdgeInsets.all(15),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Align(
                        alignment: AlignmentDirectional.centerStart,
                        child: StatusPill(
                          label: q.courseTitle,
                          color: p.accentSoft,
                          bgColor: p.accentBg,
                          borderColor: p.accentBorder,
                          compact: true,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    StatusPill(
                      label: q.statusText.isNotEmpty ? q.statusText : 'باز برای شرکت',
                      color: isPrimary ? p.success : p.textSecondary,
                      bgColor: isPrimary ? p.successBg : p.pillBg,
                      compact: true,
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(
                  q.title,
                  style: TextStyle(color: p.textPrimary, fontSize: 16, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 14),
                if (isPrimary)
                  PrimaryGlowButton(
                    palette: p,
                    height: 46,
                    label: 'مشاهده قوانین و شروع آزمون',
                    icon: Icons.chevron_left_rounded,
                    loading: ec.isLoadingRules,
                    onPressed: () async {
                      final err = await c.openQuizRules(q);
                      if (err != null && mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
                      }
                    },
                  )
                else
                  GlassPillButton(
                    palette: p,
                    expand: true,
                    height: 44,
                    radius: 14,
                    label: 'باز کردن آزمون مودل در مرورگر',
                    icon: Icons.open_in_browser_rounded,
                    onPressed: () => c.platform.openUrl(q.joinUrl),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildHistoryList(AppController c, AppPalette p) {
    final list = c.quizHistoryRepo.attempts;
    if (list.isEmpty) {
      return Center(
        child: Text(
          'هنوز آزمون تکمیل‌شده‌ای ثبت نشده است.',
          style: TextStyle(color: p.textMuted, fontSize: 13),
        ),
      );
    }

    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
      itemCount: list.length,
      itemBuilder: (ctx, i) {
        final att = list[i];
        return Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: GlassCard(
            palette: p,
            padding: const EdgeInsets.all(15),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Align(
                        alignment: AlignmentDirectional.centerStart,
                        child: StatusPill(
                          label: att.courseTitle.isNotEmpty ? att.courseTitle : 'درس',
                          color: p.accentSoft,
                          bgColor: p.accentBg,
                          compact: true,
                        ),
                      ),
                    ),
                    StatusPill(
                      label: '✓ تکمیل‌شده (${toPersianDigits(att.answeredCount)}/${toPersianDigits(att.totalQuestions)})',
                      color: p.success,
                      bgColor: p.successBg,
                      compact: true,
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(
                  att.examTitle,
                  style: TextStyle(color: p.textPrimary, fontSize: 15.5, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 4),
                Text(
                  '${att.completedAtJalali} • ${toPersianDigits(att.completedAtTime)}',
                  style: TextStyle(color: p.textMuted, fontSize: 11.5),
                ),
                const SizedBox(height: 12),
                GlassPillButton(
                  palette: p,
                  expand: true,
                  height: 42,
                  radius: 13,
                  active: true,
                  icon: Icons.auto_awesome_rounded,
                  label: 'تحلیل پاسخ‌ها با جمنای',
                  onPressed: () {
                    c.analyzeQuizWithGemini(
                      'لطفاً پاسخ‌های آزمون تکمیل‌شده «${att.examTitle}» از درس «${att.courseTitle}» را بررسی کن، '
                      'اشکالات و سؤالات بی‌پاسخ را توضیح بده و گزارش پیشرفت درسی کوتاه ارائه کن.',
                    );
                  },
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  // ---------------------------------------------------------------------------
  // Rules View (Read-Only Confirmation)
  // ---------------------------------------------------------------------------
  Widget _buildRulesView(ExamRunnerController ec, AppPalette p) {
    final info = ec.sessionInfo;
    if (info == null) return const SizedBox.shrink();

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
          child: Row(
            children: [
              FrostedIconButton(
                palette: p,
                icon: Icons.arrow_forward_rounded,
                tooltip: 'بازگشت به لیست آزمون‌ها',
                size: 40,
                onTap: ec.backToList,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'شرایط و قوانین آزمون',
                  style: TextStyle(color: p.textPrimary, fontSize: 16.5, fontWeight: FontWeight.w800),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
            children: [
              GlassCard(
                palette: p,
                glow: true,
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      info.examTitle,
                      style: TextStyle(color: p.textPrimary, fontSize: 17.5, fontWeight: FontWeight.w800),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      '${info.studentName}  •  شماره دانشجویی: ${toPersianDigits(info.studentNumber)}',
                      style: TextStyle(color: p.textMuted, fontSize: 12),
                    ),
                    const SizedBox(height: 12),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        StatusPill(
                          label: '${toPersianDigits(info.totalQuestions)} سؤال',
                          color: p.accentSoft,
                          bgColor: p.accentBg,
                          icon: Icons.help_outline_rounded,
                        ),
                        StatusPill(
                          label: '${toPersianDigits(info.durationMinutes)} دقیقه',
                          color: p.accentSoft,
                          bgColor: p.accentBg,
                          icon: Icons.timer_outlined,
                        ),
                        StatusPill(
                          label: 'بازگشت: ${info.allowBacktracking ? 'مجاز' : 'غیرمجاز'}',
                          color: info.allowBacktracking ? p.success : p.warn,
                          bgColor: info.allowBacktracking ? p.successBg : p.warnBg,
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                    ...info.rules.map((r) => Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Padding(
                                padding: const EdgeInsets.only(top: 6),
                                child: Container(
                                  width: 6,
                                  height: 6,
                                  decoration: BoxDecoration(color: p.accent, shape: BoxShape.circle),
                                ),
                              ),
                              const SizedBox(width: 9),
                              Expanded(
                                child: Text(
                                  r,
                                  style: TextStyle(color: p.textSecondary, fontSize: 13, height: 1.55),
                                ),
                              ),
                            ],
                          ),
                        )),
                    if (ec.rulesErrorText.isNotEmpty) ...[
                      const SizedBox(height: 10),
                      Text(
                        ec.rulesErrorText,
                        style: TextStyle(color: p.danger, fontSize: 12.5, fontWeight: FontWeight.w700),
                      ),
                    ],
                    const SizedBox(height: 16),
                    PrimaryGlowButton(
                      palette: p,
                      label: 'تأیید و شروع آزمون',
                      icon: Icons.play_arrow_rounded,
                      loading: ec.isStarting,
                      onPressed: () => _confirmStart(ec, p, info),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Future<void> _confirmStart(ExamRunnerController ec, AppPalette p, QuizSessionInfo info) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: p.bgElevated,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
        title: Text('تأیید شروع آزمون', style: TextStyle(color: p.textPrimary, fontWeight: FontWeight.w800)),
        content: Text(
          'آیا از شروع «${info.examTitle}» مطمئن هستید؟\n\n'
          'مدت زمان: ${toPersianDigits(info.durationMinutes)} دقیقه\n'
          'پس از تأیید، شمارش معکوس رسمی آغاز می‌شود.',
          style: TextStyle(color: p.textSecondary, fontSize: 13, height: 1.55),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text('انصراف', style: TextStyle(color: p.textMuted)),
          ),
          ElevatedButton(
            style: ElevatedButton.styleFrom(
              backgroundColor: p.accent,
              foregroundColor: p.onAccent,
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('شروع کن', style: TextStyle(fontWeight: FontWeight.w800)),
          ),
        ],
      ),
    );
    if (ok == true) await ec.startConfirmedAttempt();
  }

  // ---------------------------------------------------------------------------
  // Screen 5: Live Active Exam Runner (Exact Nano Banana Layout)
  // ---------------------------------------------------------------------------
  Widget _buildActiveExamView(AppController c, ExamRunnerController ec, AppPalette p) {
    final att = ec.attempt;
    final q = ec.currentQuestion;
    if (att == null || q == null) return const SizedBox.shrink();

    final total = att.questions.length;
    final cleanTitle = q.imageUrl.isNotEmpty ? stripImgTags(q.title) : q.title.trim();
    final isLtrQ = isMostlyLtr(cleanTitle);
    final selectedId = (ec.answers[q.id]?['selected_id'] ?? '').toString();
    final pending = ec.pendingAction;
    final proposedId = (pending != null && pending.questionId == q.id) ? pending.optionId : '';

    final timerColor = ec.remainingSeconds <= 120
        ? p.danger
        : (ec.remainingSeconds <= 300 ? p.warn : p.accent);
    final timerBg = ec.remainingSeconds <= 120
        ? p.dangerBg
        : (ec.remainingSeconds <= 300 ? p.warnBg : p.accentBg);

    return Column(
      children: [
            // Compact Top Exam Console Card (exact match to Screen 5!)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
              child: GlassCard(
                palette: p,
                radius: 20,
                padding: const EdgeInsets.all(13),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        BrandLogoBadge(palette: p, size: 32),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            ec.sessionInfo?.examTitle ?? 'آزمون فعال',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                          ),
                        ),
                        const SizedBox(width: 6),
                        StatusPill(
                          label: ec.saveStatusText,
                          color: p.success,
                          bgColor: p.successBg,
                          compact: true,
                        ),
                        const SizedBox(width: 6),
                        StatusPill(
                          label: toPersianDigits(formatCountdown(ec.remainingSeconds)),
                          color: timerColor,
                          bgColor: timerBg,
                          borderColor: timerColor.withValues(alpha: 0.6),
                          compact: true,
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        Text(
                          'سؤال ${toPersianDigits(q.number)} از ${toPersianDigits(total)}',
                          style: TextStyle(color: p.textSecondary, fontSize: 12, fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: ClipRRect(
                            borderRadius: BorderRadius.circular(999),
                            child: LinearProgressIndicator(
                              value: total > 0 ? (ec.currentIdx + 1) / total : 0,
                              minHeight: 6,
                              backgroundColor: p.inputBg,
                              valueColor: AlwaysStoppedAnimation<Color>(p.accent),
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    // Full-width "ارسال متن سؤال به جمنای"
                    GlassPillButton(
                      palette: p,
                      expand: true,
                      height: 40,
                      radius: 12,
                      icon: Icons.edit_note_rounded,
                      label: 'ارسال متن سؤال به جمنای',
                      onPressed: c.sendCurrentExamQuestionToGemini,
                    ),
                    const SizedBox(height: 8),
                    // Crisp 50/50 Side-by-Side Toggles (zero ellipsis on 360px!)
                    Row(
                      children: [
                        Expanded(
                          child: _ExamTogglePill(
                            palette: p,
                            active: ec.allowGeminiControl,
                            activeColor: p.accentSoft,
                            activeBg: p.accentBg,
                            activeBorder: p.accentBorder,
                            icon: Icons.auto_awesome_rounded,
                            label: ec.allowGeminiControl
                                ? 'انتخاب جمنای: روشن'
                                : 'انتخاب جمنای: خاموش',
                            onTap: () => ec.setGeminiAnswerControl(!ec.allowGeminiControl),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: _ExamTogglePill(
                            palette: p,
                            active: ec.autoApprove,
                            activeColor: p.warn,
                            activeBg: p.warnBg,
                            activeBorder: p.warnBorder,
                            icon: Icons.bolt_rounded,
                            label: ec.autoApprove
                                ? 'Auto Approve: روشن'
                                : 'Auto Approve: خاموش',
                            onTap: () => ec.setAutoApprove(!ec.autoApprove),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),

            // Scrollable Approval Banner + Question Card (zero FAB overlap!)
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(16, 2, 16, 20),
                children: [
                  if (pending != null) ...[
                    Container(
                      margin: const EdgeInsets.only(bottom: 12),
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: p.accentBg,
                        borderRadius: BorderRadius.circular(18),
                        border: Border.all(color: p.accentBorder, width: 1.4),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Icon(Icons.auto_awesome_rounded, color: p.accent, size: 18),
                              const SizedBox(width: 6),
                              Expanded(
                                child: Text(
                                  'پیشنهاد دستیار جمنای',
                                  style: TextStyle(color: p.accentSoft, fontSize: 13.5, fontWeight: FontWeight.w800),
                                ),
                              ),
                              if (pending.action == 'select')
                                StatusPill(
                                  label: 'گزینه ${toPersianDigits(pending.optionNumber)}',
                                  color: p.accentSoft,
                                  bgColor: p.inputBg,
                                  borderColor: p.accentBorder,
                                  compact: true,
                                ),
                            ],
                          ),
                          const SizedBox(height: 6),
                          Text(
                            _describePendingAction(pending),
                            style: TextStyle(color: p.textPrimary, fontSize: 12.5, height: 1.45),
                          ),
                          const SizedBox(height: 12),
                          Row(
                            children: [
                              Expanded(
                                child: GlassPillButton(
                                  palette: p,
                                  height: 42,
                                  radius: 12,
                                  color: Colors.white,
                                  bgColor: p.success.withValues(alpha: 0.78),
                                  borderColor: p.success,
                                  icon: Icons.check_rounded,
                                  label: 'تأیید و ثبت',
                                  onPressed: () => ec.resolvePendingGeminiAction(true, source: 'ui'),
                                ),
                              ),
                              const SizedBox(width: 10),
                              Expanded(
                                child: GlassPillButton(
                                  palette: p,
                                  height: 42,
                                  radius: 12,
                                  color: p.danger,
                                  bgColor: p.dangerBg,
                                  borderColor: p.dangerBorder,
                                  icon: Icons.close_rounded,
                                  label: 'رد',
                                  onPressed: () => ec.resolvePendingGeminiAction(false, source: 'ui'),
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ],

                  // Unified Question + Options Card
                  GlassCard(
                    palette: p,
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        SelectableText(
                          '${q.number}. $cleanTitle',
                          textDirection: isLtrQ ? TextDirection.ltr : TextDirection.rtl,
                          textAlign: isLtrQ ? TextAlign.left : TextAlign.right,
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 15.5,
                            fontWeight: FontWeight.w800,
                            height: 1.55,
                          ),
                        ),
                        if (q.imageUrl.isNotEmpty) ...[
                          const SizedBox(height: 12),
                          if (ec.loadingImage)
                            const Center(child: CircularProgressIndicator())
                          else if (ec.imageCache.containsKey(q.imageUrl))
                            ClipRRect(
                              borderRadius: BorderRadius.circular(12),
                              child: Image.memory(ec.imageCache[q.imageUrl]!, fit: BoxFit.contain),
                            )
                          else if (ec.imageError.isNotEmpty)
                            Text(ec.imageError, style: TextStyle(color: p.danger, fontSize: 12)),
                        ],
                        const SizedBox(height: 16),

                        ...List.generate(q.options.length, (i) {
                          final opt = q.options[i];
                          final isSel = selectedId == opt.id;
                          final isProp = proposedId.isNotEmpty && proposedId == opt.id && !isSel;
                          final isLtrO = isMostlyLtr(opt.text);

                          final bg = isSel
                              ? p.accentBg
                              : (isProp ? p.warnBg : p.inputBg);
                          final bd = isSel
                              ? p.accent
                              : (isProp ? p.warn : p.inputBorder);

                          return Padding(
                            padding: const EdgeInsets.only(bottom: 10),
                            child: Material(
                              color: bg,
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(14),
                                side: BorderSide(color: bd, width: (isSel || isProp) ? 1.6 : 1),
                              ),
                              child: InkWell(
                                borderRadius: BorderRadius.circular(14),
                                onTap: () {
                                  HapticFeedback.selectionClick();
                                  ec.selectOptionManually(q.id, opt.id);
                                },
                                child: Container(
                                  constraints: const BoxConstraints(minHeight: 54),
                                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                                  child: Directionality(
                                    textDirection: isLtrO ? TextDirection.ltr : TextDirection.rtl,
                                    child: Row(
                                      children: [
                                        Container(
                                          width: 22,
                                          height: 22,
                                          decoration: BoxDecoration(
                                            shape: BoxShape.circle,
                                            color: isSel ? p.accent : Colors.transparent,
                                            border: Border.all(
                                              color: isSel
                                                  ? p.accent
                                                  : (isProp ? p.warn : p.textMuted),
                                              width: 1.8,
                                            ),
                                          ),
                                          child: isSel
                                              ? Icon(Icons.check_rounded, size: 14, color: p.onAccent)
                                              : null,
                                        ),
                                        const SizedBox(width: 10),
                                        Container(
                                          width: 24,
                                          height: 24,
                                          alignment: Alignment.center,
                                          decoration: BoxDecoration(
                                            color: p.pillBg,
                                            borderRadius: BorderRadius.circular(7),
                                          ),
                                          child: Text(
                                            toPersianDigits(i + 1),
                                            style: TextStyle(
                                              color: isSel ? p.accentSoft : p.textSecondary,
                                              fontSize: 12,
                                              fontWeight: FontWeight.w800,
                                            ),
                                          ),
                                        ),
                                        const SizedBox(width: 10),
                                        Expanded(
                                          child: Text(
                                            opt.text,
                                            style: TextStyle(
                                              color: p.textPrimary,
                                              fontSize: 14,
                                              fontWeight: isSel ? FontWeight.w800 : FontWeight.w500,
                                              height: 1.4,
                                            ),
                                          ),
                                        ),
                                        if (isProp) ...[
                                          const SizedBox(width: 6),
                                          StatusPill(
                                            label: 'پیشنهاد جمنای',
                                            color: p.onAccent,
                                            bgColor: p.accent,
                                            compact: true,
                                          ),
                                        ],
                                      ],
                                    ),
                                  ),
                                ),
                              ),
                            ),
                          );
                        }),

                        if (selectedId.isNotEmpty)
                          Align(
                            alignment: AlignmentDirectional.centerStart,
                            child: TextButton.icon(
                              onPressed: () => ec.clearCurrentAnswer(),
                              icon: Icon(Icons.clear_rounded, size: 16, color: p.textMuted),
                              label: Text('پاک کردن انتخاب', style: TextStyle(color: p.textMuted, fontSize: 12)),
                            ),
                          ),
                      ],
                    ),
                  ),
                ],
              ),
            ),

            // Fixed Bottom Exam Bar with Integrated Golden Gemini Voice Pill (zero option overlap!)
            Container(
              padding: const EdgeInsets.fromLTRB(14, 10, 14, 10),
              decoration: BoxDecoration(
                color: p.navBg,
                border: Border(top: BorderSide(color: p.cardBorder)),
              ),
              child: Row(
                children: [
                  if (att.allowBacktracking) ...[
                    GlassPillButton(
                      palette: p,
                      height: 44,
                      radius: 13,
                      label: 'قبلی',
                      onPressed: ec.currentIdx > 0 ? ec.goPrevQuestion : null,
                    ),
                    const SizedBox(width: 8),
                  ],
                  // Docked Golden Circular Gemini Mic Button (never covers options!)
                  Tooltip(
                    message: 'باز کردن مینی‌شیت صوتی جمنای',
                    child: Container(
                      width: 46,
                      height: 46,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        gradient: LinearGradient(colors: [p.accent, p.accentDeep]),
                        boxShadow: [BoxShadow(color: p.accentGlow, blurRadius: 12, offset: const Offset(0, 2))],
                      ),
                      child: Material(
                        color: Colors.transparent,
                        child: InkWell(
                          customBorder: const CircleBorder(),
                          onTap: widget.onOpenGeminiMiniSheet,
                          child: Icon(Icons.mic_rounded, color: p.onAccent, size: 22),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: PrimaryGlowButton(
                      palette: p,
                      height: 44,
                      radius: 13,
                      label: ec.currentIdx >= total - 1 ? 'مرور و ثبت نهایی' : 'سؤال بعدی',
                      onPressed: ec.goNextOrReview,
                    ),
                  ),
                ],
              ),
            ),
          ],
        );
  }

  String _describePendingAction(PendingExamAction act) {
    final qn = toPersianDigits(act.questionNumber);
    if (act.action == 'select') {
      final on = toPersianDigits(act.optionNumber);
      final base = 'سؤال $qn: انتخاب گزینه $on («${act.optionText}»)';
      if (act.goNext) return '$base، ذخیره و رفتن به سؤال بعدی';
      if (act.saveOption) return '$base و ذخیره در سرور';
      return base;
    }
    if (act.action == 'clear') return 'سؤال $qn: پاک کردن گزینه انتخاب‌شده';
    if (act.direction == 'prev') return 'بازگشت از سؤال $qn به سؤال قبلی';
    if (act.direction == 'review') return 'ذخیره سؤال $qn و رفتن به صفحه مرور پاسخ‌نامه';
    return 'ذخیره سؤال $qn و رفتن به سؤال بعدی';
  }

  // ---------------------------------------------------------------------------
  // Review View & Result View
  // ---------------------------------------------------------------------------
  Widget _buildReviewView(ExamRunnerController ec, AppPalette p) {
    final att = ec.attempt;
    if (att == null) return const SizedBox.shrink();

    final answered = att.questions
        .where((q) => (ec.answers[q.id]?['selected_id'] ?? '').toString().trim().isNotEmpty)
        .length;
    final total = att.questions.length;

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  'مرور پاسخ‌نامه و ثبت نهایی',
                  style: TextStyle(color: p.textPrimary, fontSize: 16.5, fontWeight: FontWeight.w800),
                ),
              ),
              StatusPill(
                label: toPersianDigits(formatCountdown(ec.remainingSeconds)),
                color: p.accent,
                bgColor: p.accentBg,
                icon: Icons.timer_rounded,
              ),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Align(
            alignment: AlignmentDirectional.centerStart,
            child: Text(
              'پاسخ‌داده‌شده: ${toPersianDigits(answered)} از ${toPersianDigits(total)}  •  بی‌پاسخ: ${toPersianDigits(total - answered)}',
              style: TextStyle(color: p.textSecondary, fontSize: 12.5, fontWeight: FontWeight.w700),
            ),
          ),
        ),
        const SizedBox(height: 10),
        Expanded(
          child: ListView.builder(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
            itemCount: att.questions.length,
            itemBuilder: (ctx, i) {
              final q = att.questions[i];
              final selId = (ec.answers[q.id]?['selected_id'] ?? '').toString();
              final optTxt = q.options.where((o) => o.id == selId).firstOrNull?.text ?? '';
              return Container(
                margin: const EdgeInsets.only(bottom: 8),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: p.cardBg,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: p.cardBorder),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${q.number}. ${stripImgTags(q.title)}',
                      style: TextStyle(color: p.textPrimary, fontSize: 13, fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 4),
                    Text(
                      optTxt.isNotEmpty ? optTxt : 'بدون پاسخ',
                      style: TextStyle(
                        color: optTxt.isNotEmpty ? p.accentSoft : p.danger,
                        fontSize: 12.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
              );
            },
          ),
        ),
        Container(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          decoration: BoxDecoration(
            color: p.navBg,
            border: Border(top: BorderSide(color: p.cardBorder)),
          ),
          child: Row(
            children: [
              if (att.allowBacktracking) ...[
                Expanded(
                  child: GlassPillButton(
                    palette: p,
                    height: 48,
                    radius: 14,
                    label: 'بازگشت به سؤالات',
                    onPressed: ec.backFromReviewToExam,
                  ),
                ),
                const SizedBox(width: 10),
              ],
              Expanded(
                child: PrimaryGlowButton(
                  palette: p,
                  height: 48,
                  label: 'ثبت نهایی آزمون',
                  icon: Icons.check_circle_rounded,
                  loading: ec.isSubmitting,
                  onPressed: ec.submitExam,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildResultView(AppController c, ExamRunnerController ec, AppPalette p) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: GlassCard(
          palette: p,
          glow: true,
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.check_circle_rounded, size: 62, color: p.accent),
              const SizedBox(height: 14),
              Text(
                ec.finishResultMessage.isNotEmpty ? ec.finishResultMessage : 'آزمون با موفقیت ثبت شد.',
                textAlign: TextAlign.center,
                style: TextStyle(color: p.textPrimary, fontSize: 16.5, fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 20),
              PrimaryGlowButton(
                palette: p,
                label: 'تحلیل پاسخ‌ها با Gemini Live',
                icon: Icons.auto_awesome_rounded,
                onPressed: () {
                  c.analyzeQuizWithGemini(
                    'لطفاً پاسخ‌های آخرین آزمون تکمیل‌شده من («${ec.lastCompletedExamTitle}») را بررسی کن، '
                    'اشکالات یا سؤالات بی‌پاسخ را دقیق توضیح بده و گزارش پیشرفت درسی کوتاه ارائه کن.',
                  );
                },
              ),
              const SizedBox(height: 10),
              GlassPillButton(
                palette: p,
                expand: true,
                height: 44,
                radius: 14,
                label: 'بازگشت به لیست آزمون‌ها',
                onPressed: ec.backToList,
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ExamTogglePill extends StatelessWidget {
  const _ExamTogglePill({
    required this.palette,
    required this.active,
    required this.activeColor,
    required this.activeBg,
    required this.activeBorder,
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final AppPalette palette;
  final bool active;
  final Color activeColor;
  final Color activeBg;
  final Color activeBorder;
  final IconData icon;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final fg = active ? activeColor : palette.textSecondary;
    return Material(
      color: active ? activeBg : palette.cardSubtle,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(12),
        side: BorderSide(color: active ? activeBorder : palette.cardBorder, width: active ? 1.3 : 1),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: () {
          HapticFeedback.selectionClick();
          onTap();
        },
        child: Container(
          height: 38,
          padding: const EdgeInsets.symmetric(horizontal: 8),
          alignment: Alignment.center,
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(icon, size: 15, color: fg),
                const SizedBox(width: 5),
                Text(
                  label,
                  style: TextStyle(
                    color: fg,
                    fontSize: 11.5,
                    fontWeight: active ? FontWeight.w800 : FontWeight.w700,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
