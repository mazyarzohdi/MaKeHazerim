import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../../domain/services/exam_runner_controller.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screens 5 & 6: Quizzes List/History + Distraction-Free Active Exam Runner.
/// Obsidian Calm & Solar Gold minimalist redesign preserving 100% of text-first
/// extraction, anti-skip/stale guards, Gemini approval banner, and Auto Approve.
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
  // Screen 5: Quizzes List & Completed History
  // ---------------------------------------------------------------------------
  Widget _buildListView(AppController c, ExamRunnerController ec, AppPalette p) {
    return Column(
      children: [
        // 1. Borderless Minimalist Header (no duplicate scan pill!)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          child: Row(
            children: [
              BrandLogoBadge(palette: p, size: 32),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'آزمون‌ها',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 18,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              const SizedBox(width: 6),
              if (ec.isScanning)
                SizedBox(
                  width: 36,
                  height: 36,
                  child: Center(
                    child: SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2, color: p.accent),
                    ),
                  ),
                )
              else
                FrostedIconButton(
                  palette: p,
                  icon: Icons.refresh_rounded,
                  tooltip: 'بروزرسانی آزمون‌ها',
                  size: 36,
                  onTap: c.scanActiveAccountQuizzes,
                ),
              const SizedBox(width: 8),
              GestureDetector(
                onTap: () => _pickAccount(c, p),
                child: Container(
                  height: 34,
                  padding: const EdgeInsets.symmetric(horizontal: 11),
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        c.activeRuntime.config.label,
                        style: TextStyle(
                          color: p.textPrimary,
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(width: 3),
                      Icon(Icons.keyboard_arrow_down_rounded, size: 16, color: p.textMuted),
                    ],
                  ),
                ),
              ),
              if (!c.hasAnyVadanaLogin) ...[
                const SizedBox(width: 6),
                VadanaLoginButton(controller: c, palette: p),
              ],
            ],
          ),
        ),

        // 2. Full-Width Apple-Style Segmented Control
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

        const SizedBox(height: 14),

        Expanded(
          child: _listSubTab == 0
              ? _buildActiveQuizzesList(c, ec, p)
              : _buildHistoryList(c, p),
        ),

        // Subtle Direct Portal Footer Link (zero box!)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(Icons.link_rounded, size: 14, color: p.textMuted),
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
      ],
    );
  }

  Widget _buildActiveQuizzesList(AppController c, ExamRunnerController ec, AppPalette p) {
    final hasHistory = c.quizHistoryRepo.attempts.isNotEmpty;

    if (ec.quizzes.isEmpty) {
      return ListView(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 16),
        children: [
          GlassCard(
            palette: p,
            padding: const EdgeInsets.all(24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Container(
                  width: 56,
                  height: 56,
                  decoration: BoxDecoration(
                    color: p.accentBg,
                    shape: BoxShape.circle,
                  ),
                  child: Icon(Icons.assignment_outlined, size: 26, color: p.accent),
                ),
                const SizedBox(height: 14),
                Text(
                  'آزمون فعالی بارگذاری نشده است',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 15.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  ec.listStatusText,
                  textAlign: TextAlign.center,
                  style: TextStyle(color: p.textSecondary, fontSize: 12.5, height: 1.55),
                ),
                const SizedBox(height: 18),
                PrimaryGlowButton(
                  palette: p,
                  height: 44,
                  label: 'بروزرسانی آزمون‌ها',
                  icon: Icons.refresh_rounded,
                  loading: ec.isScanning,
                  onPressed: c.scanActiveAccountQuizzes,
                ),
                if (!c.activeRuntime.isVadanaLoggedIn) ...[
                  const SizedBox(height: 10),
                  GlassPillButton(
                    palette: p,
                    expand: true,
                    height: 42,
                    radius: 13,
                    label: 'ورود به حساب وادانا',
                    icon: Icons.login_rounded,
                    onPressed: c.openVadanaLogin,
                  ),
                ],
              ],
            ),
          ),
          if (hasHistory) ...[
            const SizedBox(height: 14),
            _buildGeminiHistoryBanner(p),
          ],
          const SizedBox(height: 14),
          DeveloperSiteFooter(
            palette: p,
            compact: true,
            onTap: () => c.platform.openUrl(developerSiteUrl),
          ),
        ],
      );
    }

    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
      itemCount: ec.quizzes.length + (hasHistory ? 1 : 0),
      itemBuilder: (ctx, i) {
        if (i == ec.quizzes.length) {
          return Padding(
            padding: const EdgeInsets.only(top: 4),
            child: _buildGeminiHistoryBanner(p),
          );
        }
        final q = ec.quizzes[i];
        final isPrimary = q.kind == 'zabanquiz';
        return Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Container(
            decoration: BoxDecoration(
              color: p.cardBg,
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: p.cardBorder, width: 0.85),
            ),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(18),
              child: IntrinsicHeight(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    if (isPrimary) Container(width: 3.5, color: p.success),
                    Expanded(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Container(
                                  width: 7,
                                  height: 7,
                                  decoration: BoxDecoration(
                                    color: isPrimary ? p.success : p.textMuted,
                                    shape: BoxShape.circle,
                                  ),
                                ),
                                const SizedBox(width: 7),
                                Expanded(
                                  child: Text(
                                    q.statusText.isNotEmpty
                                        ? q.statusText
                                        : (isPrimary ? 'آماده شرکت' : 'آزمون مودل'),
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      color: isPrimary ? p.success : p.textMuted,
                                      fontSize: 12,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 10),
                            Text(
                              q.title,
                              style: TextStyle(
                                color: p.textPrimary,
                                fontSize: 16,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              q.courseTitle,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(color: p.textSecondary, fontSize: 12.5),
                            ),
                            const SizedBox(height: 16),
                            if (isPrimary)
                              Row(
                                children: [
                                  Expanded(
                                    child: PrimaryGlowButton(
                                      palette: p,
                                      height: 44,
                                      label: 'ورود به آزمون',
                                      loading: ec.isLoadingRules,
                                      onPressed: () async {
                                        final err = await c.openQuizRules(q);
                                        if (err != null && mounted) {
                                          ScaffoldMessenger.of(context)
                                              .showSnackBar(SnackBar(content: Text(err)));
                                        }
                                      },
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  GlassPillButton(
                                    palette: p,
                                    height: 44,
                                    radius: 14,
                                    active: true,
                                    icon: Icons.auto_awesome_rounded,
                                    label: 'کمک جمنای',
                                    onPressed: widget.onOpenGeminiMiniSheet,
                                  ),
                                ],
                              )
                            else
                              GlassPillButton(
                                palette: p,
                                expand: true,
                                height: 42,
                                radius: 13,
                                label: 'باز کردن آزمون در مرورگر',
                                icon: Icons.open_in_browser_rounded,
                                onPressed: () => c.platform.openUrl(q.joinUrl),
                              ),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _buildGeminiHistoryBanner(AppPalette p) {
    return Material(
      color: p.isDark ? const Color(0xFF19160E) : p.accentBg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(15),
        side: BorderSide(color: p.accentBorder.withValues(alpha: 0.35)),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(15),
        onTap: () {
          HapticFeedback.selectionClick();
          setState(() => _listSubTab = 1);
        },
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 14),
          child: Row(
            children: [
              Icon(Icons.auto_awesome_rounded, color: p.accent, size: 19),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'تحلیل عملکرد آزمون‌های قبلی با Gemini',
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              Icon(Icons.chevron_left_rounded, color: p.textMuted, size: 20),
            ],
          ),
        ),
      ),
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
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        att.courseTitle.isNotEmpty ? att.courseTitle : 'درس',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: p.accentSoft,
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    StatusPill(
                      label:
                          '✓ ${toPersianDigits(att.answeredCount)} از ${toPersianDigits(att.totalQuestions)}',
                      color: p.success,
                      bgColor: p.successBg,
                      compact: true,
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Text(
                  att.examTitle,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 15.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  '${att.completedAtJalali} • ${toPersianDigits(att.completedAtTime)}',
                  style: TextStyle(color: p.textMuted, fontSize: 11.5),
                ),
                const SizedBox(height: 14),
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
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.arrow_forward_rounded,
                tooltip: 'بازگشت به لیست آزمون‌ها',
                size: 38,
                onTap: ec.backToList,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  'شرایط و قوانین آزمون',
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 16.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
            children: [
              GlassCard(
                palette: p,
                padding: const EdgeInsets.all(18),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      info.examTitle,
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 5),
                    Text(
                      '${info.studentName}  •  شماره دانشجویی: ${toPersianDigits(info.studentNumber)}',
                      style: TextStyle(color: p.textMuted, fontSize: 12),
                    ),
                    const SizedBox(height: 14),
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
                    Divider(height: 1, color: p.hairline),
                    const SizedBox(height: 14),
                    ...info.rules.map((r) => Padding(
                          padding: const EdgeInsets.only(bottom: 9),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Padding(
                                padding: const EdgeInsets.only(top: 7),
                                child: Container(
                                  width: 5,
                                  height: 5,
                                  decoration: BoxDecoration(
                                    color: p.accent,
                                    shape: BoxShape.circle,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 10),
                              Expanded(
                                child: Text(
                                  r,
                                  style: TextStyle(
                                    color: p.textSecondary,
                                    fontSize: 13,
                                    height: 1.55,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        )),
                    if (ec.rulesErrorText.isNotEmpty) ...[
                      const SizedBox(height: 10),
                      Text(
                        ec.rulesErrorText,
                        style: TextStyle(
                          color: p.danger,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                    const SizedBox(height: 18),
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
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
        title: Text(
          'تأیید شروع آزمون',
          style: TextStyle(color: p.textPrimary, fontWeight: FontWeight.w800),
        ),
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
  // Screen 6: Distraction-Free Active Exam Runner (Exact Approved Design)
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
    final formattedTimer = _shortExamTimer(ec.remainingSeconds);

    return Column(
      children: [
        // 1. Distraction-Free Borderless Header + Tabular Gold Timer Pill
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              BrandLogoBadge(palette: p, size: 32),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      ec.sessionInfo?.examTitle ?? 'آزمون فعال',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 16,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      'سؤال ${toPersianDigits(q.number)} از ${toPersianDigits(total)}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: p.textSecondary, fontSize: 12),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 10),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 7),
                decoration: BoxDecoration(
                  color: p.cardBg,
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(color: p.cardBorder),
                ),
                child: Directionality(
                  textDirection: TextDirection.ltr,
                  child: Text(
                    toPersianDigits(formattedTimer),
                    style: TextStyle(
                      color: timerColor,
                      fontSize: 14,
                      fontWeight: FontWeight.w800,
                      fontFeatures: const [FontFeature.tabularFigures()],
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),

        // 2. Edge-to-Edge 3px Solar Gold Progress Bar
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: ClipRRect(
            borderRadius: BorderRadius.circular(999),
            child: LinearProgressIndicator(
              value: total > 0 ? (ec.currentIdx + 1) / total : 0,
              minHeight: 3.5,
              backgroundColor: p.inputBg,
              valueColor: AlwaysStoppedAnimation<Color>(p.accent),
            ),
          ),
        ),

        // 3. Single-Row Compact 46px Gemini Control Strip
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
          child: Container(
            height: 46,
            padding: const EdgeInsets.symmetric(horizontal: 8),
            decoration: BoxDecoration(
              color: p.cardBg,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: p.cardBorder, width: 0.85),
            ),
            child: Row(
              children: [
                Expanded(
                  child: _SingleRowExamToggle(
                    palette: p,
                    active: ec.allowGeminiControl,
                    activeBg: p.segmentActiveBg,
                    activeFg: p.textPrimary,
                    icon: Icons.auto_awesome_rounded,
                    iconColor: ec.allowGeminiControl ? p.accent : p.textMuted,
                    label: ec.allowGeminiControl ? 'انتخاب جمنای: روشن' : 'انتخاب جمنای: خاموش',
                    onTap: () => ec.setGeminiAnswerControl(!ec.allowGeminiControl),
                  ),
                ),
                const SizedBox(width: 6),
                _SingleRowExamToggle(
                  palette: p,
                  active: ec.autoApprove,
                  activeBg: p.warnBg,
                  activeFg: p.warn,
                  label: 'Auto Approve',
                  onTap: () => ec.setAutoApprove(!ec.autoApprove),
                ),
                const SizedBox(width: 4),
                FrostedIconButton(
                  palette: p,
                  bare: true,
                  icon: Icons.send_outlined,
                  tooltip: 'ارسال متن سؤال به جمنای',
                  size: 34,
                  onTap: c.sendCurrentExamQuestionToGemini,
                ),
              ],
            ),
          ),
        ),

        // 4. Scrollable Inline Proposal Banner + Borderless-Canvas Question & Tactile Options
        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 6, 16, 20),
            children: [
              if (pending != null) ...[
                Container(
                  margin: const EdgeInsets.only(bottom: 18),
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: p.isDark ? const Color(0xFF1A170E) : p.accentBg,
                    borderRadius: BorderRadius.circular(16),
                    border: Border.all(
                      color: p.accentBorder.withValues(alpha: 0.48),
                      width: 1,
                    ),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(Icons.auto_awesome_rounded, color: p.accent, size: 17),
                          const SizedBox(width: 7),
                          Expanded(
                            child: Text(
                              pending.action == 'select'
                                  ? 'پیشنهاد جمنای: گزینه ${toPersianDigits(pending.optionNumber)} (${pending.optionText})'
                                  : _describePendingAction(pending),
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: p.accentSoft,
                                fontSize: 13.5,
                                fontWeight: FontWeight.w800,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: Material(
                              color: p.success,
                              borderRadius: BorderRadius.circular(12),
                              child: InkWell(
                                borderRadius: BorderRadius.circular(12),
                                onTap: () {
                                  HapticFeedback.lightImpact();
                                  ec.resolvePendingGeminiAction(true, source: 'ui');
                                },
                                child: SizedBox(
                                  height: 40,
                                  child: Row(
                                    mainAxisAlignment: MainAxisAlignment.center,
                                    children: [
                                      Icon(Icons.check_rounded, size: 17, color: p.onAccent),
                                      const SizedBox(width: 6),
                                      Text(
                                        'تأیید و ثبت',
                                        style: TextStyle(
                                          color: p.onAccent,
                                          fontSize: 13,
                                          fontWeight: FontWeight.w800,
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: GlassPillButton(
                              palette: p,
                              height: 40,
                              radius: 12,
                              color: p.danger,
                              bgColor: p.cardBg,
                              borderColor: p.cardBorder,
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

              // Question Typography directly on Obsidian Canvas (no heavy outer card!)
              SelectableText(
                '${q.number}. $cleanTitle',
                textDirection: isLtrQ ? TextDirection.ltr : TextDirection.rtl,
                textAlign: isLtrQ ? TextAlign.left : TextAlign.right,
                style: TextStyle(
                  color: p.textPrimary,
                  fontSize: 16.5,
                  fontWeight: FontWeight.w800,
                  height: 1.55,
                ),
              ),

              if (q.imageUrl.isNotEmpty) ...[
                const SizedBox(height: 14),
                if (ec.loadingImage)
                  Center(child: CircularProgressIndicator(color: p.accent, strokeWidth: 2.5))
                else if (ec.imageCache.containsKey(q.imageUrl))
                  ClipRRect(
                    borderRadius: BorderRadius.circular(14),
                    child: Image.memory(ec.imageCache[q.imageUrl]!, fit: BoxFit.contain),
                  )
                else if (ec.imageError.isNotEmpty)
                  Text(ec.imageError, style: TextStyle(color: p.danger, fontSize: 12)),
              ],

              const SizedBox(height: 18),

              // Spacious 54px Tactile Option Cards
              ...List.generate(q.options.length, (i) {
                final opt = q.options[i];
                final isSel = selectedId == opt.id;
                final isProp = proposedId.isNotEmpty && proposedId == opt.id;
                final isHighlighted = isSel || isProp;
                final isLtrO = isMostlyLtr(opt.text);

                final bg = isHighlighted
                    ? (p.isDark ? const Color(0xFF1C1910) : p.accentBg)
                    : p.cardBg;
                final bd = isHighlighted ? p.accent : p.cardBorder;

                return Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Material(
                    color: bg,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(14),
                      side: BorderSide(color: bd, width: isHighlighted ? 1.4 : 0.85),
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
                                width: 20,
                                height: 20,
                                decoration: BoxDecoration(
                                  shape: BoxShape.circle,
                                  color: isSel ? p.accent : Colors.transparent,
                                  border: Border.all(
                                    color: isHighlighted ? p.accent : p.textMuted,
                                    width: 1.8,
                                  ),
                                ),
                                child: isSel
                                    ? Icon(Icons.check_rounded, size: 13, color: p.onAccent)
                                    : (isProp
                                        ? Center(
                                            child: Container(
                                              width: 8,
                                              height: 8,
                                              decoration: BoxDecoration(
                                                color: p.accent,
                                                shape: BoxShape.circle,
                                              ),
                                            ),
                                          )
                                        : null),
                              ),
                              const SizedBox(width: 10),
                              Container(
                                width: 24,
                                height: 24,
                                alignment: Alignment.center,
                                decoration: BoxDecoration(
                                  color: p.inputBg,
                                  borderRadius: BorderRadius.circular(7),
                                ),
                                child: Text(
                                  toPersianDigits(i + 1),
                                  style: TextStyle(
                                    color: isHighlighted ? p.accentSoft : p.textSecondary,
                                    fontSize: 11.5,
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
                                    fontSize: 14.5,
                                    fontWeight: isHighlighted ? FontWeight.w700 : FontWeight.w500,
                                    height: 1.4,
                                  ),
                                ),
                              ),
                              if (isProp) ...[
                                const SizedBox(width: 8),
                                StatusPill(
                                  label: 'پیشنهاد جمنای',
                                  color: p.accent,
                                  bgColor: p.accentBg,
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
                    icon: Icon(Icons.clear_rounded, size: 15, color: p.textMuted),
                    label: Text(
                      'پاک کردن انتخاب',
                      style: TextStyle(color: p.textMuted, fontSize: 12),
                    ),
                  ),
                ),
            ],
          ),
        ),

        // 5. Clean Thumb-Zone Bottom Exam Bar with Centered Solar-Gold Mic Button
        Container(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          decoration: BoxDecoration(
            color: p.navBg,
            border: Border(top: BorderSide(color: p.hairline)),
          ),
          child: Row(
            children: [
              if (att.allowBacktracking)
                SizedBox(
                  width: 90,
                  child: GlassPillButton(
                    palette: p,
                    height: 44,
                    radius: 13,
                    label: 'قبلی',
                    onPressed: ec.currentIdx > 0 ? ec.goPrevQuestion : null,
                  ),
                )
              else
                const SizedBox(width: 90),
              const Spacer(),
              Tooltip(
                message: 'باز کردن مینی‌شیت صوتی جمنای',
                child: Container(
                  width: 48,
                  height: 48,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: p.accent,
                    boxShadow: [
                      BoxShadow(
                        color: p.accentGlow,
                        blurRadius: 14,
                        offset: const Offset(0, 2),
                      ),
                    ],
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
              const Spacer(),
              SizedBox(
                width: 112,
                child: PrimaryGlowButton(
                  palette: p,
                  height: 44,
                  radius: 13,
                  label: ec.currentIdx >= total - 1 ? 'مرور و ثبت' : 'سؤال بعدی',
                  onPressed: ec.goNextOrReview,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  String _shortExamTimer(int totalSeconds) {
    final s = totalSeconds < 0 ? 0 : totalSeconds;
    final h = s ~/ 3600;
    final m = (s % 3600) ~/ 60;
    final sec = s % 60;
    if (h > 0) {
      return '${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}:${sec.toString().padLeft(2, '0')}';
    }
    return '${m.toString().padLeft(2, '0')}:${sec.toString().padLeft(2, '0')}';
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
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 16.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              StatusPill(
                label: toPersianDigits(_shortExamTimer(ec.remainingSeconds)),
                color: p.accent,
                bgColor: p.cardBg,
                borderColor: p.cardBorder,
                icon: Icons.timer_outlined,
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
              style: TextStyle(color: p.textSecondary, fontSize: 12.5, fontWeight: FontWeight.w600),
            ),
          ),
        ),
        const SizedBox(height: 12),
        Expanded(
          child: ListView.separated(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
            itemCount: att.questions.length,
            separatorBuilder: (_, _) => const SizedBox(height: 8),
            itemBuilder: (ctx, i) {
              final q = att.questions[i];
              final selId = (ec.answers[q.id]?['selected_id'] ?? '').toString();
              final optTxt = q.options.where((o) => o.id == selId).firstOrNull?.text ?? '';
              return GlassCard(
                palette: p,
                radius: 14,
                padding: const EdgeInsets.all(13),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '${q.number}. ${stripImgTags(q.title)}',
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 5),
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
            border: Border(top: BorderSide(color: p.hairline)),
          ),
          child: Row(
            children: [
              if (att.allowBacktracking) ...[
                Expanded(
                  child: GlassPillButton(
                    palette: p,
                    height: 46,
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
                  height: 46,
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
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.check_circle_rounded, size: 58, color: p.accent),
              const SizedBox(height: 14),
              Text(
                ec.finishResultMessage.isNotEmpty
                    ? ec.finishResultMessage
                    : 'آزمون با موفقیت ثبت شد.',
                textAlign: TextAlign.center,
                style: TextStyle(
                  color: p.textPrimary,
                  fontSize: 16,
                  fontWeight: FontWeight.w800,
                ),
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

class _SingleRowExamToggle extends StatelessWidget {
  const _SingleRowExamToggle({
    required this.palette,
    required this.active,
    required this.activeBg,
    required this.activeFg,
    required this.label,
    required this.onTap,
    this.icon,
    this.iconColor,
  });

  final AppPalette palette;
  final bool active;
  final Color activeBg;
  final Color activeFg;
  final String label;
  final VoidCallback onTap;
  final IconData? icon;
  final Color? iconColor;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: active ? activeBg : Colors.transparent,
      borderRadius: BorderRadius.circular(10),
      child: InkWell(
        borderRadius: BorderRadius.circular(10),
        onTap: () {
          HapticFeedback.selectionClick();
          onTap();
        },
        child: Container(
          height: 32,
          padding: const EdgeInsets.symmetric(horizontal: 10),
          alignment: Alignment.center,
          child: FittedBox(
            fit: BoxFit.scaleDown,
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (icon != null) ...[
                  Icon(icon, size: 15, color: iconColor ?? (active ? activeFg : palette.textMuted)),
                  const SizedBox(width: 5),
                ],
                Text(
                  label,
                  style: TextStyle(
                    color: active ? activeFg : palette.textMuted,
                    fontSize: 12,
                    fontWeight: active ? FontWeight.w800 : FontWeight.w600,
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
