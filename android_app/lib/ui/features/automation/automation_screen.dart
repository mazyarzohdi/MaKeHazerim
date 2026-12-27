import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 3: Vadana Class Automation, Weekly Schedule & Simultaneous Multi-Account
/// Redesigned to exact Nano Banana visual polish.
class AutomationScreen extends StatefulWidget {
  const AutomationScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onOpenReports,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onOpenReports;

  @override
  State<AutomationScreen> createState() => _AutomationScreenState();
}

class _AutomationScreenState extends State<AutomationScreen> {
  int _subTab = 0; // 0=برنامه و کلاس‌ها, 1=همه اکانت‌ها, 2=ورود وادانا, 3=لاگ
  bool _showTimingOptions = false;
  final TextEditingController _unitQueryCtrl = TextEditingController();
  final TextEditingController _termUrlCtrl = TextEditingController();
  final TextEditingController _studentIdCtrl = TextEditingController();
  final TextEditingController _passwordCtrl = TextEditingController();

  String _boundAccId = '';
  bool _rememberPw = true;
  bool _obscurePw = true;
  bool _searchingUnits = false;
  List<VadamapUnit> _unitResults = const [];
  VadamapUnit? _selectedUnit;

  void _syncLoginFields() {
    final rt = widget.controller.activeRuntime;
    if (_boundAccId != rt.config.id) {
      _boundAccId = rt.config.id;
      _termUrlCtrl.text = rt.config.termUrl;
      _studentIdCtrl.text = rt.config.studentId;
      _passwordCtrl.text = rt.cachedPassword;
      _rememberPw = rt.config.rememberPassword;
      _unitQueryCtrl.text = rt.config.unitName;
      _selectedUnit = null;
      _unitResults = const [];
    }
  }

  @override
  void dispose() {
    _unitQueryCtrl.dispose();
    _termUrlCtrl.dispose();
    _studentIdCtrl.dispose();
    _passwordCtrl.dispose();
    super.dispose();
  }

  Future<void> _searchUnits() async {
    final q = _unitQueryCtrl.text.trim();
    if (q.isEmpty) return;
    setState(() => _searchingUnits = true);
    try {
      final results = await widget.controller.searchVadamapUnits(q);
      if (mounted) setState(() => _unitResults = results);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('خطا در جستجوی وادامپ: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _searchingUnits = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    _syncLoginFields();
    final c = widget.controller;
    final p = widget.palette;
    final iranNow = c.iranClock.nowIran();
    final dayName = weekdayNamesFa[dartWeekdayToIran(iranNow.weekday)];
    final hm = '${iranNow.hour.toString().padLeft(2, '0')}:${iranNow.minute.toString().padLeft(2, '0')}';

    return Column(
      children: [
        // 1. Sleek Floating Header Card (exact match to Nano Banana Screen 3)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: GlassCard(
            palette: p,
            radius: 20,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            child: Row(
              children: [
                BrandLogoBadge(palette: p, size: 38),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'اتوماسیون کلاس‌ها',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(color: p.textPrimary, fontSize: 15.5, fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 1),
                      Text(
                        '$dayName • ${toPersianDigits(hm)}${c.iranClock.synced ? ' (ساعت ایران)' : ''}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(color: p.textMuted, fontSize: 11.5, fontWeight: FontWeight.w600),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                FrostedIconButton(
                  palette: p,
                  icon: Icons.refresh_rounded,
                  tooltip: 'بروزرسانی لیست دروس',
                  size: 38,
                  onTap: () async {
                    final err = await c.refreshVadanaCourses(c.activeRuntime.config.id);
                    if (err != null && context.mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
                    }
                  },
                ),
              ],
            ),
          ),
        ),

        // 2. Floating Pill Sub-Tabs directly on canvas (no extra heavy box!)
        SizedBox(
          height: 38,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            children: [
              _SubPill(
                palette: p,
                label: 'برنامه و کلاس‌ها',
                selected: _subTab == 0,
                onTap: () => setState(() => _subTab = 0),
              ),
              const SizedBox(width: 8),
              _SubPill(
                palette: p,
                label: 'همه اکانت‌ها (${toPersianDigits(c.allRuntimes.length)})',
                selected: _subTab == 1,
                onTap: () => setState(() => _subTab = 1),
              ),
              const SizedBox(width: 8),
              _SubPill(
                palette: p,
                label: 'ورود وادانا',
                selected: _subTab == 2,
                onTap: () => setState(() => _subTab = 2),
              ),
              const SizedBox(width: 8),
              _SubPill(
                palette: p,
                label: 'لاگ',
                selected: _subTab == 3,
                onTap: () => setState(() => _subTab = 3),
              ),
            ],
          ),
        ),

        const SizedBox(height: 10),

        Expanded(
          child: switch (_subTab) {
            0 => _buildScheduleTab(c, p),
            1 => _buildAllAccountsTab(c, p),
            2 => _buildVadanaLoginTab(c, p),
            _ => _buildLogsTab(c, p),
          },
        ),
      ],
    );
  }

  Widget _buildScheduleTab(AppController c, AppPalette p) {
    final rt = c.activeRuntime;
    final cfg = rt.config;
    final activeOcc = rt.currentOccurrence;
    final nextOcc = rt.nextOccurrence;

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 24),
      children: [
        // Glowing Hero Card: Active or Next Class
        GlassCard(
          palette: p,
          glow: cfg.automationEnabled || activeOcc != null,
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Align(
                      alignment: AlignmentDirectional.centerStart,
                      child: StatusPill(
                        label: cfg.automationEnabled
                            ? 'اتوماسیون فعال — سرویس پس‌زمینه'
                            : 'اتوماسیون خاموش',
                        color: cfg.automationEnabled ? p.success : p.textMuted,
                        bgColor: cfg.automationEnabled ? p.successBg : p.pillBg,
                        showDot: true,
                      ),
                    ),
                  ),
                  Switch(
                    value: cfg.automationEnabled,
                    onChanged: (v) => c.updateAccountAutomation(cfg.id, enabled: v),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              if (activeOcc != null) ...[
                Text(
                  'در حال برگزاری: ${activeOcc.course.title}',
                  style: TextStyle(color: p.textPrimary, fontSize: 18, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        '${activeOcc.slot.displayFa} • ورود ${toPersianDigits(cfg.preJoinMins.abs())} دقیقه ${cfg.preJoinMins >= 0 ? 'زودتر' : 'دیرتر'}',
                        style: TextStyle(color: p.textSecondary, fontSize: 12),
                      ),
                    ),
                    StatusPill(
                      label: 'هم‌اکنون فعال',
                      color: p.success,
                      bgColor: p.successBg,
                      compact: true,
                    ),
                  ],
                ),
              ] else if (nextOcc != null) ...[
                Text(
                  'کلاس بعدی: ${nextOcc.course.title}',
                  style: TextStyle(color: p.textPrimary, fontSize: 18, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 6),
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        '${nextOcc.slot.displayFa} • ورود خودکار ${toPersianDigits(cfg.preJoinMins.abs())} دقیقه ${cfg.preJoinMins >= 0 ? 'زودتر' : 'دیرتر'}',
                        style: TextStyle(color: p.textSecondary, fontSize: 12),
                      ),
                    ),
                    const SizedBox(width: 8),
                    StatusPill(
                      label: _humanRemaining(nextOcc.secondsUntilStart),
                      color: p.accentSoft,
                      bgColor: p.accentBg,
                      borderColor: p.accentBorder,
                      compact: true,
                    ),
                  ],
                ),
              ] else ...[
                Text(
                  cfg.cachedCourses.isEmpty
                      ? 'آماده اتصال به سامانه وادانا'
                      : 'کلاس زمان‌بندی‌شده‌ای برای امروز نیست',
                  style: TextStyle(color: p.textPrimary, fontSize: 16.5, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 4),
                Text(
                  cfg.cachedCourses.isEmpty
                      ? 'برای دریافت برنامه هفتگی و ورود خودکار به کلاس‌ها، وارد حساب وادانا شوید.'
                      : 'برنامه هفتگی دروس شما آماده پایش است.',
                  style: TextStyle(color: p.textSecondary, fontSize: 12.5),
                ),
                if (cfg.cachedCourses.isEmpty) ...[
                  const SizedBox(height: 12),
                  PrimaryGlowButton(
                    palette: p,
                    height: 44,
                    label: 'ورود به سامانه وادانا',
                    icon: Icons.login_rounded,
                    onPressed: () => setState(() => _subTab = 2),
                  ),
                ],
              ],

              const SizedBox(height: 10),
              InkWell(
                borderRadius: BorderRadius.circular(10),
                onTap: () => setState(() => _showTimingOptions = !_showTimingOptions),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(
                    children: [
                      Icon(Icons.tune_rounded, size: 15, color: p.accentSoft),
                      const SizedBox(width: 6),
                      Text(
                        'تنظیمات زمان ورود و خروج خودکار',
                        style: TextStyle(color: p.accentSoft, fontSize: 12, fontWeight: FontWeight.w700),
                      ),
                      const Spacer(),
                      Icon(
                        _showTimingOptions ? Icons.keyboard_arrow_up_rounded : Icons.keyboard_arrow_down_rounded,
                        color: p.textMuted,
                        size: 20,
                      ),
                    ],
                  ),
                ),
              ),

              if (_showTimingOptions) ...[
                const SizedBox(height: 8),
                Divider(height: 1, color: p.hairline),
                const SizedBox(height: 8),
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'اختلاف زمان ورود (دقیقه): ${toPersianDigits(cfg.preJoinMins > 0 ? '+${cfg.preJoinMins}' : cfg.preJoinMins)}',
                        style: TextStyle(color: p.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w600),
                      ),
                    ),
                    FrostedIconButton(
                      palette: p,
                      icon: Icons.remove_rounded,
                      tooltip: 'کاهش',
                      size: 34,
                      onTap: () => c.updateAccountAutomation(cfg.id, preJoinMins: cfg.preJoinMins - 1),
                    ),
                    const SizedBox(width: 8),
                    FrostedIconButton(
                      palette: p,
                      icon: Icons.add_rounded,
                      tooltip: 'افزایش',
                      size: 34,
                      active: true,
                      onTap: () => c.updateAccountAutomation(cfg.id, preJoinMins: cfg.preJoinMins + 1),
                    ),
                  ],
                ),
                const SizedBox(height: 4),
                Row(
                  children: [
                    Expanded(
                      child: Text('خروج خودکار در پایان کلاس', style: TextStyle(color: p.textSecondary, fontSize: 12.5)),
                    ),
                    Switch(
                      value: cfg.disconnectOnEnd,
                      onChanged: (v) => c.updateAccountAutomation(cfg.id, disconnectOnEnd: v),
                    ),
                  ],
                ),
                Row(
                  children: [
                    Expanded(
                      child: Text('انتقال خودکار به صفحه چت هنگام ورود', style: TextStyle(color: p.textSecondary, fontSize: 12.5)),
                    ),
                    Switch(
                      value: cfg.switchToChat,
                      onChanged: (v) => c.updateAccountAutomation(cfg.id, switchToChat: v),
                    ),
                  ],
                ),
              ],
            ],
          ),
        ),

        const SizedBox(height: 18),

        // Simultaneous Multi-Account Live Status Strip (exact match to Screen 3!)
        Row(
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(color: p.accent, shape: BoxShape.circle),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                'وضعیت همزمان اکانت‌ها',
                style: TextStyle(color: p.textPrimary, fontSize: 15, fontWeight: FontWeight.w800),
              ),
            ),
            TextButton.icon(
              onPressed: () => showAddAccountDialog(context, c, p),
              icon: Icon(Icons.add_rounded, size: 17, color: p.accent),
              label: Text('اکانت جدید', style: TextStyle(color: p.accentSoft, fontSize: 12, fontWeight: FontWeight.w700)),
            ),
          ],
        ),
        const SizedBox(height: 6),

        ...c.allRuntimes.map((accRt) {
          final isSel = accRt.config.id == cfg.id;
          return Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: GlassCard(
              palette: p,
              radius: 16,
              padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 10),
              borderColor: isSel ? p.accentBorder.withValues(alpha: 0.7) : null,
              child: InkWell(
                onTap: () => c.switchAccount(accRt.config.id),
                child: Row(
                  children: [
                    Container(
                      width: 9,
                      height: 9,
                      decoration: BoxDecoration(
                        color: accRt.isConnected
                            ? p.success
                            : (accRt.config.automationEnabled ? p.accent : p.textMuted),
                        shape: BoxShape.circle,
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            accRt.config.label,
                            style: TextStyle(color: p.textPrimary, fontSize: 13.5, fontWeight: FontWeight.w800),
                          ),
                          const SizedBox(height: 3),
                          StatusPill(
                            label: accRt.isConnected
                                ? 'در کلاس: ${accRt.roomTitle.isNotEmpty ? accRt.roomTitle : 'متصل'}'
                                : (accRt.config.automationEnabled ? 'آماده ورود خودکار' : 'آماده اتصال'),
                            color: accRt.isConnected
                                ? p.success
                                : (accRt.config.automationEnabled ? p.accentSoft : p.textMuted),
                            bgColor: accRt.isConnected
                                ? p.successBg
                                : (accRt.config.automationEnabled ? p.accentBg : p.pillBg),
                            compact: true,
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    if (accRt.isConnected)
                      GlassPillButton(
                        palette: p,
                        label: 'قطع',
                        height: 34,
                        color: p.danger,
                        bgColor: p.dangerBg,
                        borderColor: p.dangerBorder,
                        onPressed: () => c.disconnectAccount(accRt.config.id),
                      )
                    else
                      PrimaryGlowButton(
                        palette: p,
                        label: 'انتخاب',
                        fullWidth: false,
                        height: 34,
                        radius: 999,
                        onPressed: () {
                          c.switchAccount(accRt.config.id);
                          if (accRt.config.cachedCourses.isEmpty) {
                            setState(() => _subTab = 2);
                          }
                        },
                      ),
                  ],
                ),
              ),
            ),
          );
        }),

        const SizedBox(height: 14),

        // Weekly Course Schedule Section
        Row(
          children: [
            Expanded(
              child: Text(
                'برنامه هفتگی دروس (${toPersianDigits(cfg.cachedCourses.length)})',
                style: TextStyle(color: p.textPrimary, fontSize: 15, fontWeight: FontWeight.w800),
              ),
            ),
            TextButton.icon(
              onPressed: widget.onOpenReports,
              icon: Icon(Icons.analytics_outlined, size: 16, color: p.textSecondary),
              label: Text('گزارش حضور', style: TextStyle(color: p.textSecondary, fontSize: 12)),
            ),
          ],
        ),
        const SizedBox(height: 6),

        if (cfg.cachedCourses.isEmpty)
          GlassCard(
            palette: p,
            padding: const EdgeInsets.all(20),
            child: Column(
              children: [
                Icon(Icons.calendar_today_rounded, size: 34, color: p.textMuted),
                const SizedBox(height: 8),
                Text(
                  'هنوز درسی برای «${cfg.label}» دریافت نشده است',
                  style: TextStyle(color: p.textPrimary, fontSize: 13.5, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 10),
                GlassPillButton(
                  palette: p,
                  label: 'ورود به وادانا و دریافت دروس',
                  icon: Icons.login_rounded,
                  active: true,
                  onPressed: () => setState(() => _subTab = 2),
                ),
              ],
            ),
          )
        else
          ...cfg.cachedCourses.map((course) {
            final isNow = activeOcc?.course.courseId == course.courseId;
            return Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: GlassCard(
                palette: p,
                radius: 18,
                glow: isNow,
                padding: const EdgeInsets.all(14),
                child: Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            course.title,
                            style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                          ),
                          const SizedBox(height: 8),
                          if (course.slots.isNotEmpty)
                            Wrap(
                              spacing: 6,
                              runSpacing: 6,
                              children: course.slots
                                  .map((s) => StatusPill(
                                        label: s.displayFa,
                                        color: isNow ? p.success : p.textSecondary,
                                        bgColor: isNow ? p.successBg : p.inputBg,
                                        borderColor: isNow ? p.successBorder : p.cardBorder,
                                        compact: true,
                                      ))
                                  .toList(),
                            )
                          else
                            Text(
                              'زمان‌بندی هفتگی ثبت نشده است',
                              style: TextStyle(color: p.textMuted, fontSize: 11.5),
                            ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 10),
                    PrimaryGlowButton(
                      palette: p,
                      label: 'ورود',
                      fullWidth: false,
                      height: 38,
                      radius: 999,
                      onPressed: () async {
                        final err = await c.joinCourseNow(cfg.id, course, isAuto: false);
                        if (err != null && mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
                        }
                      },
                    ),
                  ],
                ),
              ),
            );
          }),
      ],
    );
  }

  String _humanRemaining(double seconds) {
    final totalMin = (seconds / 60).round();
    if (totalMin < 1) return 'کمتر از ۱ دقیقه';
    if (totalMin < 60) return '${toPersianDigits(totalMin)} دقیقه مانده';
    final h = totalMin ~/ 60;
    final m = totalMin % 60;
    if (h < 24) {
      return m == 0
          ? '${toPersianDigits(h)} ساعت مانده'
          : '${toPersianDigits(h)} ساعت و ${toPersianDigits(m)} دق';
    }
    final d = h ~/ 24;
    return '${toPersianDigits(d)} روز مانده';
  }

  Widget _buildAllAccountsTab(AppController c, AppPalette p) {
    final all = c.allRuntimes;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 24),
      children: [
        PrimaryGlowButton(
          palette: p,
          height: 46,
          label: 'افزودن اکانت جدید برای حضور همزمان',
          icon: Icons.person_add_alt_1_rounded,
          onPressed: () => showAddAccountDialog(context, c, p),
        ),
        const SizedBox(height: 12),
        ...all.map((rt) {
          final isSel = rt.config.id == c.activeRuntime.config.id;
          return Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: GlassCard(
              palette: p,
              glow: isSel,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          rt.config.label,
                          style: TextStyle(color: p.textPrimary, fontSize: 15, fontWeight: FontWeight.w800),
                        ),
                      ),
                      StatusPill(
                        label: rt.isConnected ? 'متصل' : rt.connStatusText,
                        color: rt.isConnected ? p.success : p.textMuted,
                        bgColor: rt.isConnected ? p.successBg : p.pillBg,
                        showDot: true,
                        compact: true,
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'دانشجو: ${rt.config.studentName.isNotEmpty ? rt.config.studentName : (rt.config.studentId.isNotEmpty ? rt.config.studentId : 'وارد نشده')}  •  '
                    '${toPersianDigits(rt.config.cachedCourses.length)} درس  •  '
                    '${toPersianDigits(rt.messages.length)} پیام',
                    style: TextStyle(color: p.textSecondary, fontSize: 12),
                  ),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Text('اتوماسیون خودکار', style: TextStyle(color: p.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w600)),
                      const SizedBox(width: 8),
                      Switch(
                        value: rt.config.automationEnabled,
                        onChanged: (v) => c.updateAccountAutomation(rt.config.id, enabled: v),
                      ),
                      const Spacer(),
                      if (!isSel)
                        GlassPillButton(
                          palette: p,
                          label: 'فعال‌کردن',
                          height: 36,
                          active: true,
                          onPressed: () => c.switchAccount(rt.config.id),
                        ),
                      if (all.length > 1) ...[
                        const SizedBox(width: 6),
                        FrostedIconButton(
                          palette: p,
                          icon: Icons.delete_outline_rounded,
                          tooltip: 'حذف اکانت',
                          size: 36,
                          danger: true,
                          onTap: () => c.removeAccount(rt.config.id),
                        ),
                      ],
                    ],
                  ),
                ],
              ),
            ),
          );
        }),
      ],
    );
  }

  Widget _buildVadanaLoginTab(AppController c, AppPalette p) {
    final rt = c.activeRuntime;
    final cfg = rt.config;

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 24),
      children: [
        GlassCard(
          palette: p,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '۱. انتخاب واحد دانشگاهی و ترم (وادامپ)',
                style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _unitQueryCtrl,
                      onSubmitted: (_) => _searchUnits(),
                      decoration: const InputDecoration(
                        hintText: 'نام واحد (مثلاً: علوم و تحقیقات، تهران مرکز)',
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  PrimaryGlowButton(
                    palette: p,
                    label: 'جستجو',
                    fullWidth: false,
                    height: 48,
                    loading: _searchingUnits,
                    onPressed: _searchUnits,
                  ),
                ],
              ),
              if (_unitResults.isNotEmpty) ...[
                const SizedBox(height: 10),
                Container(
                  constraints: const BoxConstraints(maxHeight: 190),
                  decoration: BoxDecoration(
                    color: p.inputBg,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: p.inputBorder),
                  ),
                  child: ListView.separated(
                    shrinkWrap: true,
                    itemCount: _unitResults.length,
                    separatorBuilder: (_, _) => Divider(height: 1, color: p.hairline),
                    itemBuilder: (ctx, idx) {
                      final u = _unitResults[idx];
                      return InkWell(
                        onTap: () {
                          HapticFeedback.selectionClick();
                          final term = u.terms.where((t) => t.active).firstOrNull ?? u.terms.first;
                          setState(() {
                            _selectedUnit = u;
                            _unitResults = const [];
                            _unitQueryCtrl.text = u.unitName;
                            _termUrlCtrl.text = term.url;
                          });
                          c.setAccountVadanaSelection(
                            cfg.id,
                            provinceName: u.provinceName,
                            unitName: u.unitName,
                            termTitle: term.title,
                            termUrl: term.url,
                          );
                        },
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
                          child: Row(
                            children: [
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(u.unitName, style: TextStyle(color: p.textPrimary, fontSize: 13, fontWeight: FontWeight.w700)),
                                    Text(u.provinceName, style: TextStyle(color: p.textMuted, fontSize: 11)),
                                  ],
                                ),
                              ),
                              Icon(Icons.chevron_left_rounded, color: p.accent),
                            ],
                          ),
                        ),
                      );
                    },
                  ),
                ),
              ],
              if (_selectedUnit != null && _selectedUnit!.terms.length > 1) ...[
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: _selectedUnit!.terms.map((t) {
                    final sel = _termUrlCtrl.text.trim() == t.url.trim();
                    return GlassPillButton(
                      palette: p,
                      label: t.title,
                      height: 34,
                      active: sel,
                      onPressed: () {
                        setState(() => _termUrlCtrl.text = t.url);
                        c.setAccountVadanaSelection(
                          cfg.id,
                          provinceName: _selectedUnit!.provinceName,
                          unitName: _selectedUnit!.unitName,
                          termTitle: t.title,
                          termUrl: t.url,
                        );
                      },
                    );
                  }).toList(),
                ),
              ],
              const SizedBox(height: 10),
              TextField(
                controller: _termUrlCtrl,
                textDirection: TextDirection.ltr,
                decoration: const InputDecoration(
                  labelText: 'آدرس ترم وادانا',
                  hintText: 'https://vadanaXX.ec.iau.ir/p/4042',
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        GlassCard(
          palette: p,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '۲. ورود دانشجویی (${cfg.label})',
                style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _studentIdCtrl,
                textDirection: TextDirection.ltr,
                decoration: const InputDecoration(labelText: 'شماره دانشجویی / نام کاربری'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: _passwordCtrl,
                textDirection: TextDirection.ltr,
                obscureText: _obscurePw,
                decoration: InputDecoration(
                  labelText: 'رمز عبور (رمزنگاری امن در Keystore)',
                  suffixIcon: IconButton(
                    onPressed: () => setState(() => _obscurePw = !_obscurePw),
                    icon: Icon(_obscurePw ? Icons.visibility_off_outlined : Icons.visibility_outlined),
                  ),
                ),
              ),
              const SizedBox(height: 6),
              Row(
                children: [
                  Expanded(
                    child: Text('ذخیره امن رمز عبور روی گوشی', style: TextStyle(color: p.textSecondary, fontSize: 13)),
                  ),
                  Switch(
                    value: _rememberPw,
                    onChanged: (v) => setState(() => _rememberPw = v),
                  ),
                ],
              ),
              if (rt.vadanaError.isNotEmpty) ...[
                const SizedBox(height: 4),
                Text(rt.vadanaError, style: TextStyle(color: p.danger, fontSize: 12, fontWeight: FontWeight.w700)),
              ],
              const SizedBox(height: 12),
              PrimaryGlowButton(
                palette: p,
                label: 'ورود و دریافت برنامه هفتگی',
                icon: Icons.login_rounded,
                loading: rt.isLoggingInVadana,
                onPressed: () async {
                  final err = await c.loginVadana(
                    cfg.id,
                    termUrl: _termUrlCtrl.text,
                    studentId: _studentIdCtrl.text,
                    password: _passwordCtrl.text,
                    rememberPassword: _rememberPw,
                  );
                  if (!mounted) return;
                  if (err != null) {
                    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
                  } else {
                    setState(() => _subTab = 0);
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('✓ ورود موفق به وادانا و دریافت دروس انجام شد.')),
                    );
                  }
                },
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildLogsTab(AppController c, AppPalette p) {
    if (c.logs.isEmpty) {
      return Center(child: Text('هنوز رویدادی ثبت نشده است.', style: TextStyle(color: p.textMuted)));
    }
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 24),
      itemCount: c.logs.length,
      itemBuilder: (ctx, i) {
        final log = c.logs[i];
        final col = switch (log.level) {
          'error' => p.danger,
          'warn' => p.warn,
          _ => p.accentSoft,
        };
        return Container(
          margin: const EdgeInsets.only(bottom: 7),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          decoration: BoxDecoration(
            color: p.cardSubtle,
            borderRadius: BorderRadius.circular(13),
            border: Border.all(color: p.cardBorder),
          ),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                toPersianDigits(log.timeStr),
                style: TextStyle(color: col, fontSize: 11, fontWeight: FontWeight.w700),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  log.accountLabel.isNotEmpty ? '[${log.accountLabel}] ${log.text}' : log.text,
                  style: TextStyle(color: p.textPrimary, fontSize: 12.5, height: 1.45),
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _SubPill extends StatelessWidget {
  const _SubPill({
    required this.palette,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final AppPalette palette;
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 170),
        padding: const EdgeInsets.symmetric(horizontal: 14),
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: selected ? palette.accent : palette.cardSubtle,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: selected ? palette.accent : palette.cardBorder),
        ),
        child: Text(
          label,
          style: TextStyle(
            color: selected ? palette.onAccent : palette.textSecondary,
            fontSize: 12,
            fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
          ),
        ),
      ),
    );
  }
}
