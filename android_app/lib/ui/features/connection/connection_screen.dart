import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/bot_controls_section.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 3: Auto-Message Bot, Manual Connection & Background Timer.
/// Split into 2 focused sub-tabs:
/// 0: «ربات پیام خودکار» (always-visible Repeat Bot + One-Time Greeting)
/// 1: «اتصال دستی و تایمر» (clean URL field + separate Paste/Clear buttons + Hero Timer)
class ConnectionScreen extends StatefulWidget {
  const ConnectionScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onBack,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onBack;

  @override
  State<ConnectionScreen> createState() => _ConnectionScreenState();
}

class _ConnectionScreenState extends State<ConnectionScreen> {
  final TextEditingController _urlCtrl = TextEditingController();
  final TextEditingController _sessionCtrl = TextEditingController();
  String _boundAccId = '';
  bool _obscureSession = true;
  bool _showSessionField = false;

  void _syncFields() {
    final rt = widget.controller.activeRuntime;
    if (_boundAccId != rt.config.id) {
      _boundAccId = rt.config.id;
      _urlCtrl.text = rt.config.roomUrl;
      _sessionCtrl.text = rt.config.sessionOverride;
      _showSessionField = rt.config.sessionOverride.trim().isNotEmpty;
    }
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    _sessionCtrl.dispose();
    super.dispose();
  }

  Future<void> _pasteUrl() async {
    final data = await Clipboard.getData(Clipboard.kTextPlain);
    final txt = data?.text?.trim() ?? '';
    if (txt.isEmpty) {
      if (mounted) {
        showActionToast(
          context,
          widget.palette,
          'متنی در کلیپ‌بورد برای جای‌گذاری پیدا نشد',
          isSuccess: false,
        );
      }
      return;
    }
    _urlCtrl.text = txt;
    widget.controller.updateAccountRoomConfig(
      widget.controller.activeRuntime.config.id,
      roomUrl: txt,
    );
    if (mounted) {
      setState(() {});
      showActionToast(context, widget.palette, 'لینک کلاس جای‌گذاری شد');
    }
  }

  Future<void> _toggleConnect() async {
    final c = widget.controller;
    final rt = c.activeRuntime;
    if (rt.isConnected || rt.isBusyConnecting) {
      await c.disconnectAccount(rt.config.id);
      return;
    }
    c.updateAccountRoomConfig(
      rt.config.id,
      roomUrl: _urlCtrl.text.trim(),
      sessionOverride: _sessionCtrl.text.trim(),
    );
    final err = await c.connectAccount(rt.config.id);
    if (!mounted) return;
    if (err != null) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
    } else {
      widget.onBack();
    }
  }

  @override
  Widget build(BuildContext context) {
    _syncFields();
    final c = widget.controller;
    final p = widget.palette;
    final rt = c.activeRuntime;
    final cfg = rt.config;
    final subTab = c.connectionSubTab;

    return Column(
      children: [
        // 1. Borderless Header with Account Switcher Pill
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.arrow_forward_rounded,
                tooltip: 'بازگشت به چت',
                size: 38,
                onTap: widget.onBack,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  'ربات، اتصال و تایمر',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 16.5,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              const SizedBox(width: 8),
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
                      Container(
                        width: 6.5,
                        height: 6.5,
                        decoration: BoxDecoration(
                          color: rt.isConnected ? p.success : p.accent,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 6),
                      ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 88),
                        child: Text(
                          cfg.label,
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
            ],
          ),
        ),

        // 2. Two Focused Sub-Tabs
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
          child: PillSegmentedBar(
            palette: p,
            labels: const ['ربات پیام خودکار', 'اتصال دستی و تایمر'],
            selectedIndex: subTab,
            onSelected: c.setConnectionSubTab,
          ),
        ),

        Expanded(
          child: subTab == 0
              ? _buildBotTab(c, p)
              : _buildManualConnectTab(c, p),
        ),
      ],
    );
  }

  Widget _buildBotTab(AppController c, AppPalette p) {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 28),
      children: [
        BotControlsSection(
          controller: c,
          palette: p,
        ),
        const SizedBox(height: 16),
        DeveloperSiteFooter(
          palette: p,
          compact: true,
          onTap: () => c.platform.openUrl(developerSiteUrl),
        ),
      ],
    );
  }

  Widget _buildManualConnectTab(AppController c, AppPalette p) {
    final rt = c.activeRuntime;
    final cfg = rt.config;
    final timerRunning = rt.timerDeadline != null;
    final totalDisplaySecs = timerRunning
        ? rt.timerRemainingSeconds
        : (rt.timerHours * 3600 + rt.timerMinutes * 60 + rt.timerSeconds);
    final parts = formatCountdown(totalDisplaySecs).split(':');
    final hh = toPersianDigits(parts.isNotEmpty ? parts[0] : '00');
    final mm = toPersianDigits(parts.length > 1 ? parts[1] : '00');
    final ss = toPersianDigits(parts.length > 2 ? parts[2] : '00');

    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 2, 16, 28),
      children: [
        // Room URL & Connect Card (clean uncluttered field + separate Paste/Clear buttons row)
        GlassCard(
          palette: p,
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'لینک اتاق ادوبی کانکت',
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 14.5,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  if (c.vpnStatus.viaVpn)
                    StatusPill(
                      label: c.settings.bypassVpnForClasses ? 'بایپس VPN فعال' : 'VPN روشن',
                      color: c.settings.bypassVpnForClasses ? p.success : p.warn,
                      bgColor: c.settings.bypassVpnForClasses ? p.successBg : p.warnBg,
                      compact: true,
                    ),
                ],
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _urlCtrl,
                textDirection: TextDirection.ltr,
                onChanged: (v) {
                  c.updateAccountRoomConfig(cfg.id, roomUrl: v);
                  setState(() {});
                },
                decoration: const InputDecoration(
                  hintText: 'https://vadavc.../room/?session=...',
                ),
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: GlassPillButton(
                      palette: p,
                      height: 38,
                      radius: 11,
                      icon: Icons.content_paste_rounded,
                      label: 'جای‌گذاری لینک',
                      active: _urlCtrl.text.trim().isEmpty,
                      onPressed: _pasteUrl,
                    ),
                  ),
                  const SizedBox(width: 8),
                  GlassPillButton(
                    palette: p,
                    height: 38,
                    radius: 11,
                    icon: Icons.clear_rounded,
                    label: 'پاک',
                    onPressed: _urlCtrl.text.isEmpty
                        ? null
                        : () {
                            _urlCtrl.clear();
                            c.updateAccountRoomConfig(cfg.id, roomUrl: '');
                            setState(() {});
                          },
                  ),
                ],
              ),
              const SizedBox(height: 10),

              // Collapsible Manual Session Token Row
              InkWell(
                borderRadius: BorderRadius.circular(8),
                onTap: () => setState(() => _showSessionField = !_showSessionField),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        'توکن Session دستی',
                        style: TextStyle(
                          color: p.textSecondary,
                          fontSize: 12.5,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(width: 4),
                      Icon(
                        _showSessionField
                            ? Icons.keyboard_arrow_up_rounded
                            : Icons.keyboard_arrow_down_rounded,
                        size: 18,
                        color: p.textMuted,
                      ),
                    ],
                  ),
                ),
              ),
              if (_showSessionField) ...[
                const SizedBox(height: 8),
                TextField(
                  controller: _sessionCtrl,
                  textDirection: TextDirection.ltr,
                  obscureText: _obscureSession,
                  onChanged: (v) => c.updateAccountRoomConfig(cfg.id, sessionOverride: v),
                  decoration: InputDecoration(
                    hintText: 'توکن Session اختیاری (در صورت نبود در لینک)',
                    suffixIcon: IconButton(
                      onPressed: () => setState(() => _obscureSession = !_obscureSession),
                      icon: Icon(
                        _obscureSession
                            ? Icons.visibility_off_outlined
                            : Icons.visibility_outlined,
                        size: 19,
                        color: p.textMuted,
                      ),
                    ),
                  ),
                ),
              ],

              const SizedBox(height: 14),
              PrimaryGlowButton(
                palette: p,
                label: (rt.isConnected || rt.isBusyConnecting)
                    ? 'قطع اتصال کلاس'
                    : 'اتصال به کلاس',
                icon: (rt.isConnected || rt.isBusyConnecting)
                    ? Icons.link_off_rounded
                    : Icons.power_settings_new_rounded,
                danger: rt.isConnected || rt.isBusyConnecting,
                onPressed: _toggleConnect,
              ),
            ],
          ),
        ),

        const SizedBox(height: 12),

        // Hero Background Auto-Connect Timer Card
        GlassCard(
          palette: p,
          glow: timerRunning,
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      'تایمر اتصال خودکار',
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 14.5,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  StatusPill(
                    label: timerRunning ? 'فعال' : 'پس‌زمینه',
                    color: timerRunning ? p.accentSoft : p.textMuted,
                    bgColor: timerRunning ? p.accentBg : p.inputBg,
                    showDot: timerRunning,
                    compact: true,
                  ),
                ],
              ),
              const SizedBox(height: 18),

              Center(
                child: Directionality(
                  textDirection: TextDirection.ltr,
                  child: Text.rich(
                    TextSpan(
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 32,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 1.2,
                        fontFeatures: const [FontFeature.tabularFigures()],
                      ),
                      children: [
                        TextSpan(text: hh),
                        TextSpan(text: ' : ', style: TextStyle(color: p.accent)),
                        TextSpan(text: mm),
                        TextSpan(text: ' : ', style: TextStyle(color: p.accent)),
                        TextSpan(text: ss),
                      ],
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 18),

              Row(
                children: [
                  Expanded(
                    child: _CompactTimerPill(
                      palette: p,
                      valueText: '${toPersianDigits(rt.timerHours)} ساعت',
                      onMinus: timerRunning
                          ? null
                          : () => c.setTimerDuration(cfg.id, hours: rt.timerHours - 1),
                      onPlus: timerRunning
                          ? null
                          : () => c.setTimerDuration(cfg.id, hours: rt.timerHours + 1),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: _CompactTimerPill(
                      palette: p,
                      valueText: '${toPersianDigits(rt.timerMinutes)} دقیقه',
                      onMinus: timerRunning
                          ? null
                          : () => c.setTimerDuration(cfg.id, minutes: rt.timerMinutes - 5),
                      onPlus: timerRunning
                          ? null
                          : () => c.setTimerDuration(cfg.id, minutes: rt.timerMinutes + 5),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: _CompactTimerPill(
                      palette: p,
                      valueText: '${toPersianDigits(rt.timerSeconds)} ثانیه',
                      onMinus: timerRunning
                          ? null
                          : () => c.setTimerDuration(cfg.id, seconds: rt.timerSeconds - 10),
                      onPlus: timerRunning
                          ? null
                          : () => c.setTimerDuration(cfg.id, seconds: rt.timerSeconds + 10),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),

              PrimaryGlowButton(
                palette: p,
                danger: timerRunning,
                label: timerRunning ? 'لغو تایمر' : 'شروع تایمر',
                onPressed: () async {
                  if (timerRunning) {
                    await c.cancelTimer(cfg.id);
                    if (mounted) {
                      showActionToast(context, p, 'تایمر اتصال لغو شد', isSuccess: false);
                    }
                  } else {
                    c.updateAccountRoomConfig(cfg.id, roomUrl: _urlCtrl.text.trim());
                    final err = await c.startTimer(cfg.id);
                    if (err != null && mounted) {
                      ScaffoldMessenger.of(context)
                          .showSnackBar(SnackBar(content: Text(err)));
                    } else if (mounted) {
                      showActionToast(context, p, 'تایمر اتصال خودکار شروع شد');
                    }
                  }
                },
              ),
            ],
          ),
        ),

        const SizedBox(height: 16),
        DeveloperSiteFooter(
          palette: p,
          compact: true,
          onTap: () => c.platform.openUrl(developerSiteUrl),
        ),
      ],
    );
  }
}

class _CompactTimerPill extends StatelessWidget {
  const _CompactTimerPill({
    required this.palette,
    required this.valueText,
    this.onMinus,
    this.onPlus,
  });

  final AppPalette palette;
  final String valueText;
  final VoidCallback? onMinus;
  final VoidCallback? onPlus;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: 40,
      padding: const EdgeInsets.symmetric(horizontal: 4),
      decoration: BoxDecoration(
        color: palette.inputBg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: palette.cardBorder),
      ),
      child: Row(
        children: [
          InkWell(
            borderRadius: BorderRadius.circular(8),
            onTap: onMinus == null
                ? null
                : () {
                    HapticFeedback.selectionClick();
                    onMinus!();
                  },
            child: Padding(
              padding: const EdgeInsets.all(5),
              child: Icon(Icons.remove_rounded, size: 14, color: palette.textMuted),
            ),
          ),
          Expanded(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                valueText,
                style: TextStyle(
                  color: palette.textPrimary,
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ),
          InkWell(
            borderRadius: BorderRadius.circular(8),
            onTap: onPlus == null
                ? null
                : () {
                    HapticFeedback.selectionClick();
                    onPlus!();
                  },
            child: Padding(
              padding: const EdgeInsets.all(5),
              child: Icon(Icons.add_rounded, size: 14, color: palette.accent),
            ),
          ),
        ],
      ),
    );
  }
}
