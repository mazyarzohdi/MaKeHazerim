import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 4: Classes & Auto-Join — Streamlined 3-sub-tab redesign.
/// Sub-tabs: 0=برنامه و دروس | 1=ورود وادانا | 2=اکانت‌ها و لاگ
/// Replaces stacked Auto-Join + VPN + Accounts cards with ONE compact control card
/// so 3-4 weekly courses appear immediately above the fold without scrolling.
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
  int _accountsOrLogsSegment = 0; // Inside sub-tab 2: 0=اکانت‌ها, 1=لاگ سیستم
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

  String _formatPreJoinFa(int mins) {
    if (mins > 0) return '${toPersianDigits(mins)} دقیقه قبل از شروع';
    if (mins < 0) return '${toPersianDigits(mins.abs())} دقیقه بعد از شروع';
    return 'دقیقاً سر ساعت شروع';
  }

  String _formatPreJoinShortFa(int mins) {
    if (mins > 0) return '${toPersianDigits(mins)} دق قبل';
    if (mins < 0) return '${toPersianDigits(mins.abs())} دق بعد';
    return 'سر ساعت';
  }

  void _showTimingSheet(AppController c, AppPalette p) {
    HapticFeedback.lightImpact();
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: p.bgElevated,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) => ListenableBuilder(
        listenable: c,
        builder: (ctx, _) {
          final cfg = c.activeRuntime.config;
          return SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(18, 12, 18, 22),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Center(
                    child: Container(
                      width: 38,
                      height: 4,
                      decoration: BoxDecoration(
                        color: p.textMuted.withValues(alpha: 0.35),
                        borderRadius: BorderRadius.circular(999),
                      ),
                    ),
                  ),
                  const SizedBox(height: 14),
                  Row(
                    children: [
                      Icon(Icons.schedule_rounded, color: p.accent, size: 20),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          'زمان‌بندی ورود و خروج (${cfg.label})',
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 15,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 14),
                  GlassCard(
                    palette: p,
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    'زمان ورود خودکار',
                                    style: TextStyle(
                                      color: p.textPrimary,
                                      fontSize: 13.5,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    _formatPreJoinFa(cfg.preJoinMins),
                                    style: TextStyle(
                                      color: cfg.preJoinMins < 0 ? p.warn : p.accentSoft,
                                      fontSize: 12,
                                      fontWeight: FontWeight.w700,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            FrostedIconButton(
                              palette: p,
                              icon: Icons.remove_rounded,
                              tooltip: 'دیرتر',
                              size: 36,
                              onTap: () => c.updateAccountAutomation(
                                cfg.id,
                                preJoinMins: cfg.preJoinMins - 1,
                              ),
                            ),
                            const SizedBox(width: 8),
                            FrostedIconButton(
                              palette: p,
                              icon: Icons.add_rounded,
                              tooltip: 'زودتر',
                              size: 36,
                              active: true,
                              onTap: () => c.updateAccountAutomation(
                                cfg.id,
                                preJoinMins: cfg.preJoinMins + 1,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: [
                            for (final mins in const [5, 2, 0])
                              GlassPillButton(
                                palette: p,
                                height: 32,
                                radius: 999,
                                active: cfg.preJoinMins == mins,
                                label: mins == 2
                                    ? '۲ دق قبل (پیشنهادی)'
                                    : _formatPreJoinShortFa(mins),
                                onPressed: () {
                                  c.updateAccountAutomation(cfg.id, preJoinMins: mins);
                                  showActionToast(
                                    context,
                                    p,
                                    'زمان ورود روی «${_formatPreJoinFa(mins)}» ذخیره شد',
                                  );
                                },
                              ),
                          ],
                        ),
                        const SizedBox(height: 14),
                        Divider(height: 1, color: p.hairline),
                        const SizedBox(height: 12),
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                'خروج خودکار در پایان کلاس',
                                style: TextStyle(
                                  color: p.textPrimary,
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                            MinimalSwitch(
                              palette: p,
                              value: cfg.disconnectOnEnd,
                              onChanged: (v) {
                                c.updateAccountAutomation(cfg.id, disconnectOnEnd: v);
                                showActionToast(
                                  context,
                                  p,
                                  v
                                      ? 'خروج خودکار در پایان کلاس فعال شد'
                                      : 'خروج خودکار در پایان کلاس غیرفعال شد',
                                  isSuccess: v,
                                );
                              },
                            ),
                          ],
                        ),
                        const SizedBox(height: 12),
                        Row(
                          children: [
                            Expanded(
                              child: Text(
                                'انتقال خودکار به صفحه چت هنگام ورود',
                                style: TextStyle(
                                  color: p.textPrimary,
                                  fontSize: 13,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                            MinimalSwitch(
                              palette: p,
                              value: cfg.switchToChat,
                              onChanged: (v) {
                                c.updateAccountAutomation(cfg.id, switchToChat: v);
                                showActionToast(
                                  context,
                                  p,
                                  v
                                      ? 'انتقال خودکار به صفحه چت فعال شد'
                                      : 'انتقال خودکار به صفحه چت غیرفعال شد',
                                  isSuccess: v,
                                );
                              },
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }

  void _showVpnBypassSheet(AppController c, AppPalette p) {
    HapticFeedback.lightImpact();
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: p.bgElevated,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) => ListenableBuilder(
        listenable: c,
        builder: (ctx, _) => SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 22),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Center(
                  child: Container(
                    width: 38,
                    height: 4,
                    decoration: BoxDecoration(
                      color: p.textMuted.withValues(alpha: 0.35),
                      borderRadius: BorderRadius.circular(999),
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    Icon(
                      c.settings.bypassVpnForClasses
                          ? Icons.shield_rounded
                          : Icons.vpn_lock_rounded,
                      color: c.settings.bypassVpnForClasses ? p.accent : p.warn,
                      size: 20,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'عبور مستقیم کلاس از VPN',
                        style: TextStyle(
                          color: p.textPrimary,
                          fontSize: 15,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                    MinimalSwitch(
                      palette: p,
                      value: c.settings.bypassVpnForClasses,
                      onChanged: (v) {
                        c.updateAppearance(bypassVpnForClasses: v);
                        showActionToast(
                          context,
                          p,
                          v
                              ? 'بایپس خودکار VPN برای کلاس‌ها فعال شد'
                              : 'بایپس خودکار VPN برای کلاس‌ها غیرفعال شد',
                          isSuccess: v,
                        );
                      },
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Text(
                  c.vpnStatus.viaVpn
                      ? (c.settings.bypassVpnForClasses
                          ? 'VPN روشن است؛ ترافیک وادانا و کلاس به‌صورت خودکار از شبکه مستقیم گوشی ارسال می‌شود.'
                          : 'VPN روشن است و بایپس خاموش است — ممکن است سرور دانشگاه اتصال را مسدود کند.')
                      : 'در حال حاضر VPN خاموش است و اتصال به کلاس به‌صورت مستقیم انجام می‌شود.',
                  style: TextStyle(color: p.textSecondary, fontSize: 12.5, height: 1.55),
                ),
                if (c.bypassProbeDetail.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
                    decoration: BoxDecoration(
                      color: c.bypassProbeOk == true ? p.successBg : p.warnBg,
                      borderRadius: BorderRadius.circular(11),
                      border: Border.all(
                        color: c.bypassProbeOk == true ? p.successBorder : p.warnBorder,
                      ),
                    ),
                    child: Text(
                      c.bypassProbeDetail,
                      style: TextStyle(
                        color: c.bypassProbeOk == true ? p.success : p.warn,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        height: 1.45,
                      ),
                    ),
                  ),
                ],
                const SizedBox(height: 14),
                Row(
                  children: [
                    Expanded(
                      child: PrimaryGlowButton(
                        palette: p,
                        height: 42,
                        icon: Icons.network_check_rounded,
                        label: c.bypassProbeBusy ? 'در حال تست...' : 'تست عبور از VPN',
                        onPressed: c.bypassProbeBusy ? null : c.probeDirectVpnBypass,
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: GlassPillButton(
                        palette: p,
                        height: 42,
                        radius: 13,
                        icon: Icons.vpn_key_outlined,
                        label: 'تنظیمات VPN',
                        onPressed: c.openAndroidVpnSettings,
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    _syncLoginFields();
    final c = widget.controller;
    final p = widget.palette;
    final subTab = c.automationSubTab.clamp(0, 2);
    final rt = c.activeRuntime;
    final iranNow = c.iranClock.nowIran();
    final jalali = gregorianToJalali(iranNow.year, iranNow.month, iranNow.day);
    final dayName = weekdayNamesFa[dartWeekdayToIran(iranNow.weekday)];
    final monthName = jalaliMonthsFa[jalali.month - 1];
    final dateSubtitle =
        '$dayName ${toPersianDigits(jalali.day)} $monthName ${toPersianDigits(jalali.year)}';

    return Column(
      children: [
        // 1. Clean Minimalist Header with Account Switcher Pill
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
                      'کلاس‌ها',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 1),
                    Text(
                      dateSubtitle,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: p.textMuted, fontSize: 11),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 6),
              // Account Switcher Pill
              GestureDetector(
                onTap: () => showAccountSwitcherSheet(context, controller: c, palette: p),
                child: Container(
                  height: 32,
                  padding: const EdgeInsets.symmetric(horizontal: 10),
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 74),
                        child: Text(
                          rt.config.label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 11.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      const SizedBox(width: 2),
                      Icon(Icons.keyboard_arrow_down_rounded, size: 15, color: p.textMuted),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 2),
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.refresh_rounded,
                tooltip: 'بروزرسانی لیست دروس',
                size: 34,
                onTap: () async {
                  final err = await c.refreshVadanaCourses(rt.config.id);
                  if (err != null && context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
                  } else if (context.mounted) {
                    showActionToast(context, p, 'لیست دروس بروزرسانی شد');
                  }
                },
              ),
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.analytics_outlined,
                tooltip: 'گزارش حضور',
                size: 34,
                onTap: widget.onOpenReports,
              ),
              if (!c.hasAnyVadanaLogin && subTab != 1) ...[
                const SizedBox(width: 4),
                VadanaLoginButton(controller: c, palette: p),
              ],
            ],
          ),
        ),

        // 2. Three Clear Sub-Tabs
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
          child: PillSegmentedBar(
            palette: p,
            labels: const ['برنامه و دروس', 'ورود وادانا', 'اکانت‌ها و لاگ'],
            selectedIndex: subTab,
            onSelected: c.setAutomationSubTab,
          ),
        ),

        Expanded(
          child: switch (subTab) {
            0 => _buildScheduleTab(c, p),
            1 => _buildVadanaLoginTab(c, p),
            _ => _buildAccountsAndLogsTab(c, p),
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
    final loggedOk = rt.isVadanaLoggedIn;
    final coursesOk = cfg.cachedCourses.isNotEmpty;
    final retryRem = rt.autoJoinNextRetryAt != null
        ? rt.autoJoinNextRetryAt!.difference(DateTime.now()).inSeconds.clamp(0, 999)
        : 0;
    final vpnActive = c.vpnStatus.viaVpn;
    final bypassOn = c.settings.bypassVpnForClasses;

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 28),
      children: [
        // ONE Compact Auto-Join Control Card (keeps courses immediately visible above the fold!)
        GlassCard(
          key: const Key('automation_compact_card'),
          palette: p,
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // Row 1: Auto-Join master toggle
              Row(
                children: [
                  Container(
                    width: 8,
                    height: 8,
                    decoration: BoxDecoration(
                      color: cfg.automationEnabled
                          ? (rt.autoJoinPhase == 'failed'
                              ? p.danger
                              : (rt.autoJoinPhase == 'not_open' ||
                                      rt.autoJoinPhase == 'attempting'
                                  ? p.warn
                                  : p.success))
                          : p.textMuted,
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      cfg.automationEnabled ? 'ورود خودکار روشن است' : 'ورود خودکار خاموش است',
                      style: TextStyle(
                        color: cfg.automationEnabled ? p.textPrimary : p.textSecondary,
                        fontSize: 13.5,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  MinimalSwitch(
                    palette: p,
                    value: cfg.automationEnabled,
                    onChanged: (v) {
                      c.updateAccountAutomation(cfg.id, enabled: v);
                      showActionToast(
                        context,
                        p,
                        v
                            ? 'ورود خودکار برای «${cfg.label}» روشن و ذخیره شد'
                            : 'ورود خودکار برای «${cfg.label}» خاموش شد',
                        isSuccess: v,
                      );
                    },
                  ),
                ],
              ),
              const SizedBox(height: 10),

              // Row 2: Compact Interactive Status Chips (Vadana • Courses • Pre-Join • VPN Bypass)
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  _CompactStatusChip(
                    palette: p,
                    done: loggedOk,
                    label: loggedOk ? 'وادانا' : 'ورود وادانا',
                    onTap: () => c.setAutomationSubTab(1),
                  ),
                  _CompactStatusChip(
                    palette: p,
                    done: coursesOk,
                    label: coursesOk
                        ? '${toPersianDigits(cfg.cachedCourses.length)} درس'
                        : 'بدون درس',
                    onTap: coursesOk
                        ? null
                        : () => c.setAutomationSubTab(1),
                  ),
                  _CompactStatusChip(
                    palette: p,
                    done: cfg.preJoinMins >= 0,
                    warn: cfg.preJoinMins < 0,
                    label: _formatPreJoinShortFa(cfg.preJoinMins),
                    onTap: () => _showTimingSheet(c, p),
                  ),
                  _CompactStatusChip(
                    key: const Key('automation_vpn_chip'),
                    palette: p,
                    done: !vpnActive || bypassOn,
                    warn: vpnActive && !bypassOn,
                    icon: Icons.vpn_lock_rounded,
                    label: vpnActive
                        ? (bypassOn ? 'VPN اوکی' : 'VPN مسدود؟')
                        : 'تست VPN',
                    onTap: () => _showVpnBypassSheet(c, p),
                  ),
                ],
              ),

              // Live status / error / retry banner (only when relevant)
              if (cfg.automationEnabled &&
                  (rt.autoJoinPhase == 'failed' ||
                      rt.autoJoinPhase == 'not_open' ||
                      rt.autoJoinPhase == 'attempting' ||
                      rt.autoJoinPhase == 'connected')) ...[
                const SizedBox(height: 10),
                _AutoJoinLiveStatusCard(
                  palette: p,
                  phase: rt.autoJoinPhase,
                  message: rt.autoJoinMessage,
                  retryRemSecs: retryRem,
                  vpnActive: vpnActive,
                  onRetry: () async {
                    final err = await c.retryActiveAutoJoinNow(cfg.id);
                    if (err != null && mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
                    }
                  },
                  onOpenVpnSettings: c.openAndroidVpnSettings,
                ),
              ],

              const SizedBox(height: 11),
              Divider(height: 1, color: p.hairline),
              const SizedBox(height: 10),

              // Row 3: Next/Active Class + Timing Sheet Button
              Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (activeOcc != null) ...[
                          Text(
                            'در حال برگزاری: ${activeOcc.course.title}',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: p.success,
                              fontSize: 13.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            activeOcc.slot.displayFa,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(color: p.textMuted, fontSize: 11.5),
                          ),
                        ] else if (nextOcc != null) ...[
                          Text(
                            'بعدی: ${nextOcc.course.title}',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: p.textPrimary,
                              fontSize: 13.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            '${nextOcc.slot.displayFa} • ${_humanRemaining(nextOcc.secondsUntilStart)}',
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(color: p.textMuted, fontSize: 11.5, height: 1.35),
                          ),
                        ] else ...[
                          Text(
                            coursesOk
                                ? 'برنامه هفتگی آماده پایش است'
                                : 'برای دریافت دروس وارد وادانا شوید',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: p.textPrimary,
                              fontSize: 13,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  GlassPillButton(
                    key: const Key('automation_timing_btn'),
                    palette: p,
                    height: 34,
                    radius: 10,
                    icon: Icons.tune_rounded,
                    label: 'زمان‌بندی',
                    onPressed: () => _showTimingSheet(c, p),
                  ),
                ],
              ),

              if (!coursesOk) ...[
                const SizedBox(height: 12),
                PrimaryGlowButton(
                  palette: p,
                  height: 42,
                  label: 'ورود به سامانه وادانا',
                  icon: Icons.login_rounded,
                  onPressed: () => c.setAutomationSubTab(1),
                ),
              ],
            ],
          ),
        ),

        const SizedBox(height: 16),

        // Weekly Course Schedule — Immediately visible in the first viewport!
        Row(
          children: [
            Expanded(
              child: Text(
                'برنامه هفتگی دروس (${toPersianDigits(cfg.cachedCourses.length)})',
                style: TextStyle(
                  color: p.textPrimary,
                  fontSize: 14.5,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ),
            if (coursesOk && !cfg.automationEnabled)
              Text(
                'ورود خودکار خاموش',
                style: TextStyle(color: p.textMuted, fontSize: 11.5),
              ),
          ],
        ),
        const SizedBox(height: 10),

        if (cfg.cachedCourses.isEmpty)
          GlassCard(
            palette: p,
            padding: const EdgeInsets.all(20),
            child: Column(
              children: [
                Icon(Icons.calendar_today_outlined, size: 28, color: p.textMuted),
                const SizedBox(height: 10),
                Text(
                  'هنوز درسی برای «${cfg.label}» دریافت نشده است',
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 13.5,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 12),
                GlassPillButton(
                  palette: p,
                  label: 'ورود به وادانا و دریافت دروس',
                  icon: Icons.login_rounded,
                  active: true,
                  onPressed: () => c.setAutomationSubTab(1),
                ),
              ],
            ),
          )
        else
          GlassCard(
            palette: p,
            padding: EdgeInsets.zero,
            child: Column(
              children: List.generate(cfg.cachedCourses.length, (idx) {
                final course = cfg.cachedCourses[idx];
                final isNow = activeOcc?.course.courseId == course.courseId;
                final slotSummary = course.slots.isNotEmpty
                    ? course.slots.map((s) => s.displayFa).join('  •  ')
                    : 'زمان‌بندی هفتگی ثبت نشده است';

                return Column(
                  children: [
                    if (idx > 0) Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
                      child: Row(
                        children: [
                          Container(
                            width: 3,
                            height: 36,
                            decoration: BoxDecoration(
                              color: isNow ? p.success : p.accent,
                              borderRadius: BorderRadius.circular(999),
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  course.title,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    color: p.textPrimary,
                                    fontSize: 14,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  slotSummary,
                                  maxLines: 2,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(
                                    color: isNow ? p.success : p.textMuted,
                                    fontSize: 11.5,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 10),
                          GlassPillButton(
                            palette: p,
                            label: 'ورود',
                            height: 36,
                            radius: 999,
                            active: isNow,
                            onPressed: () async {
                              final err = await c.joinCourseNow(cfg.id, course, isAuto: false);
                              if (err != null && mounted) {
                                ScaffoldMessenger.of(context)
                                    .showSnackBar(SnackBar(content: Text(err)));
                              }
                            },
                          ),
                        ],
                      ),
                    ),
                  ],
                );
              }),
            ),
          ),

        const SizedBox(height: 14),
        DeveloperSiteFooter(
          palette: p,
          compact: true,
          onTap: () => c.platform.openUrl(developerSiteUrl),
        ),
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

  Widget _buildAccountsAndLogsTab(AppController c, AppPalette p) {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
          child: Row(
            children: [
              Expanded(
                child: GlassPillButton(
                  palette: p,
                  height: 36,
                  radius: 11,
                  icon: Icons.people_outline_rounded,
                  label: 'اکانت‌ها (${toPersianDigits(c.allRuntimes.length)})',
                  active: _accountsOrLogsSegment == 0,
                  onPressed: () => setState(() => _accountsOrLogsSegment = 0),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: GlassPillButton(
                  palette: p,
                  height: 36,
                  radius: 11,
                  icon: Icons.receipt_long_outlined,
                  label: 'لاگ سیستم (${toPersianDigits(c.logs.length)})',
                  active: _accountsOrLogsSegment == 1,
                  onPressed: () => setState(() => _accountsOrLogsSegment = 1),
                ),
              ),
            ],
          ),
        ),
        Expanded(
          child: _accountsOrLogsSegment == 0
              ? _buildAllAccountsList(c, p)
              : _buildLogsList(c, p),
        ),
      ],
    );
  }

  Widget _buildAllAccountsList(AppController c, AppPalette p) {
    final all = c.allRuntimes;
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 28),
      children: [
        PrimaryGlowButton(
          palette: p,
          height: 44,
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
              borderColor: isSel ? p.accentBorder : p.cardBorder,
              padding: const EdgeInsets.all(15),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          rt.config.label,
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 15,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      StatusPill(
                        label: rt.isConnected ? 'متصل' : rt.connStatusText,
                        color: rt.isConnected ? p.success : p.textMuted,
                        bgColor: rt.isConnected ? p.successBg : p.inputBg,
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
                  const SizedBox(height: 12),
                  Divider(height: 1, color: p.hairline),
                  const SizedBox(height: 10),
                  Row(
                    children: [
                      Text(
                        'ورود خودکار',
                        style: TextStyle(
                          color: p.textPrimary,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(width: 10),
                      MinimalSwitch(
                        palette: p,
                        value: rt.config.automationEnabled,
                        onChanged: (v) {
                          c.updateAccountAutomation(rt.config.id, enabled: v);
                          showActionToast(
                            context,
                            p,
                            v
                                ? 'ورود خودکار برای «${rt.config.label}» روشن شد'
                                : 'ورود خودکار برای «${rt.config.label}» خاموش شد',
                            isSuccess: v,
                          );
                        },
                      ),
                      const Spacer(),
                      if (!isSel)
                        GlassPillButton(
                          palette: p,
                          label: 'فعال‌کردن',
                          height: 34,
                          active: true,
                          onPressed: () => c.switchAccount(rt.config.id),
                        ),
                      const SizedBox(width: 6),
                      GlassPillButton(
                        key: Key('automation_delete_account_${rt.config.id}'),
                        palette: p,
                        icon: Icons.delete_outline_rounded,
                        label: 'حذف',
                        height: 34,
                        color: p.danger,
                        borderColor: p.dangerBorder,
                        bgColor: p.dangerBg,
                        onPressed: () => confirmAndDeleteAccount(
                          context: context,
                          controller: c,
                          palette: p,
                          runtime: rt,
                        ),
                      ),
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
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 28),
      children: [
        GlassCard(
          palette: p,
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '۱. انتخاب واحد دانشگاهی و ترم (وادامپ)',
                style: TextStyle(
                  color: p.textPrimary,
                  fontSize: 14.5,
                  fontWeight: FontWeight.w800,
                ),
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _unitQueryCtrl,
                      onSubmitted: (_) => _searchUnits(),
                      decoration: const InputDecoration(
                        hintText: 'نام واحد (مثلاً: علوم و تحقیقات)',
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  PrimaryGlowButton(
                    palette: p,
                    label: 'جستجو',
                    fullWidth: false,
                    height: 46,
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
                    borderRadius: BorderRadius.circular(13),
                    border: Border.all(color: p.cardBorder),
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
                                    Text(
                                      u.unitName,
                                      style: TextStyle(
                                        color: p.textPrimary,
                                        fontSize: 13,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    Text(
                                      u.provinceName,
                                      style: TextStyle(color: p.textMuted, fontSize: 11),
                                    ),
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
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '۲. ورود دانشجویی (${cfg.label})',
                style: TextStyle(
                  color: p.textPrimary,
                  fontSize: 14.5,
                  fontWeight: FontWeight.w800,
                ),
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
                  labelText: 'رمز عبور (ذخیره امن روی گوشی)',
                  suffixIcon: IconButton(
                    onPressed: () => setState(() => _obscurePw = !_obscurePw),
                    icon: Icon(
                      _obscurePw ? Icons.visibility_off_outlined : Icons.visibility_outlined,
                      size: 19,
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'ذخیره امن رمز عبور روی گوشی',
                      style: TextStyle(color: p.textSecondary, fontSize: 13),
                    ),
                  ),
                  MinimalSwitch(
                    palette: p,
                    value: _rememberPw,
                    onChanged: (v) {
                      setState(() => _rememberPw = v);
                      showActionToast(
                        context,
                        p,
                        v
                            ? 'ذخیره امن رمز عبور روی گوشی فعال شد'
                            : 'ذخیره رمز عبور غیرفعال شد',
                        isSuccess: v,
                      );
                    },
                  ),
                ],
              ),
              if (rt.vadanaError.isNotEmpty) ...[
                const SizedBox(height: 8),
                Text(
                  rt.vadanaError,
                  style: TextStyle(color: p.danger, fontSize: 12, fontWeight: FontWeight.w700),
                ),
              ],
              const SizedBox(height: 14),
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
                    c.setAutomationSubTab(0);
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(
                        duration: const Duration(seconds: 5),
                        content: Text(
                          cfg.automationEnabled
                              ? '✓ ورود موفق به وادانا و دریافت دروس انجام شد.'
                              : '✓ دروس دریافت شد! برای ورود سر وقت، ورود خودکار را روشن کنید.',
                        ),
                        action: !cfg.automationEnabled
                            ? SnackBarAction(
                                label: 'روشن کردن',
                                onPressed: () =>
                                    c.updateAccountAutomation(cfg.id, enabled: true),
                              )
                            : null,
                      ),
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

  Widget _buildLogsList(AppController c, AppPalette p) {
    if (c.logs.isEmpty) {
      return Center(
        child: Text('هنوز رویدادی ثبت نشده است.', style: TextStyle(color: p.textMuted)),
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 28),
      itemCount: c.logs.length,
      separatorBuilder: (_, _) => const SizedBox(height: 7),
      itemBuilder: (ctx, i) {
        final log = c.logs[i];
        final col = switch (log.level) {
          'error' => p.danger,
          'warn' => p.warn,
          _ => p.accent,
        };
        return Container(
          padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 10),
          decoration: BoxDecoration(
            color: p.cardBg,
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
              const SizedBox(width: 9),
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

class _CompactStatusChip extends StatelessWidget {
  const _CompactStatusChip({
    super.key,
    required this.palette,
    required this.done,
    required this.label,
    this.warn = false,
    this.icon,
    this.onTap,
  });

  final AppPalette palette;
  final bool done;
  final bool warn;
  final IconData? icon;
  final String label;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final bg = warn
        ? palette.warnBg
        : (done ? palette.successBg : palette.inputBg);
    final brd = warn
        ? palette.warnBorder
        : (done ? palette.successBorder.withValues(alpha: 0.5) : palette.cardBorder);
    final fg = warn
        ? palette.warn
        : (done ? palette.success : palette.textSecondary);

    return Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(999),
        side: BorderSide(color: brd),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(999),
        onTap: onTap == null
            ? null
            : () {
                HapticFeedback.selectionClick();
                onTap!();
              },
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                icon ??
                    (warn
                        ? Icons.warning_amber_rounded
                        : (done
                            ? Icons.check_circle_rounded
                            : Icons.radio_button_unchecked_rounded)),
                size: 13,
                color: fg,
              ),
              const SizedBox(width: 4),
              Text(
                label,
                style: TextStyle(
                  color: fg,
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _AutoJoinLiveStatusCard extends StatelessWidget {
  const _AutoJoinLiveStatusCard({
    required this.palette,
    required this.phase,
    required this.message,
    required this.retryRemSecs,
    required this.vpnActive,
    required this.onRetry,
    required this.onOpenVpnSettings,
  });

  final AppPalette palette;
  final String phase;
  final String message;
  final int retryRemSecs;
  final bool vpnActive;
  final VoidCallback onRetry;
  final VoidCallback onOpenVpnSettings;

  @override
  Widget build(BuildContext context) {
    final isFailed = phase == 'failed';
    final isConnected = phase == 'connected';
    final fg = isFailed ? palette.danger : (isConnected ? palette.success : palette.warn);
    final bg = isFailed ? palette.dangerBg : (isConnected ? palette.successBg : palette.warnBg);
    final brd = isFailed
        ? palette.dangerBorder
        : (isConnected ? palette.successBorder : palette.warnBorder);
    final icon = isFailed
        ? Icons.error_outline_rounded
        : (isConnected
            ? Icons.check_circle_outline_rounded
            : (phase == 'not_open' ? Icons.hourglass_top_rounded : Icons.bolt_rounded));
    final retryNote = (retryRemSecs > 0 && (isFailed || phase == 'not_open'))
        ? ' • تلاش بعدی تا ${toPersianDigits(retryRemSecs)}ث'
        : '';

    return Container(
      padding: const EdgeInsets.all(11),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: brd),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, size: 17, color: fg),
              const SizedBox(width: 7),
              Expanded(
                child: Text(
                  '${message.isNotEmpty ? message : 'در حال بررسی ورود خودکار...'}$retryNote',
                  style: TextStyle(
                    color: fg,
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    height: 1.45,
                  ),
                ),
              ),
            ],
          ),
          if (isFailed || phase == 'not_open') ...[
            const SizedBox(height: 8),
            Row(
              children: [
                GlassPillButton(
                  palette: palette,
                  height: 30,
                  radius: 9,
                  icon: Icons.refresh_rounded,
                  label: 'تلاش مجدد الان',
                  onPressed: onRetry,
                ),
                if (isFailed && vpnActive) ...[
                  const SizedBox(width: 8),
                  GlassPillButton(
                    palette: palette,
                    height: 30,
                    radius: 9,
                    icon: Icons.vpn_key_outlined,
                    label: 'تنظیمات VPN',
                    onPressed: onOpenVpnSettings,
                  ),
                ],
              ],
            ),
          ],
        ],
      ),
    );
  }
}
