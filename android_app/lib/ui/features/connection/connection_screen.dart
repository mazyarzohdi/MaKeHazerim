import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 3: Connection & Class Control — Obsidian Calm & Solar Gold redesign.
/// Features borderless header, collapsible manual Session token, restrained soft-crimson
/// disconnect, hero tabular countdown with gold colons, and grouped slim-switch bot rows.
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
  final TextEditingController _greetingCtrl = TextEditingController();
  String _boundAccId = '';
  bool _obscureSession = true;
  bool _showSessionField = false;
  bool _showRepeatConfig = false;
  bool _showGreetingEditor = false;

  void _syncFields() {
    final rt = widget.controller.activeRuntime;
    if (_boundAccId != rt.config.id) {
      _boundAccId = rt.config.id;
      _urlCtrl.text = rt.config.roomUrl;
      _sessionCtrl.text = rt.config.sessionOverride;
      _greetingCtrl.text = rt.config.greetingText;
      _showSessionField = rt.config.sessionOverride.trim().isNotEmpty;
    }
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    _sessionCtrl.dispose();
    _greetingCtrl.dispose();
    super.dispose();
  }

  Future<void> _pasteUrl() async {
    final data = await Clipboard.getData(Clipboard.kTextPlain);
    final txt = data?.text?.trim() ?? '';
    if (txt.isEmpty) return;
    _urlCtrl.text = txt;
    widget.controller.updateAccountRoomConfig(
      widget.controller.activeRuntime.config.id,
      roomUrl: txt,
    );
    setState(() {});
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

  Future<void> _pickNumber({
    required String title,
    required List<int> presets,
    required int current,
    required String suffix,
    required ValueChanged<int> onPick,
  }) async {
    final chosen = await showFrostedPickerSheet<int>(
      context: context,
      palette: widget.palette,
      title: title,
      selectedValue: current,
      options: [
        for (final v in presets) (value: v, label: '${toPersianDigits(v)} $suffix', subtitle: null),
      ],
    );
    if (chosen != null) onPick(chosen);
  }

  @override
  Widget build(BuildContext context) {
    _syncFields();
    final c = widget.controller;
    final p = widget.palette;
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

    final transportShort = c.vpnStatus.transport.isNotEmpty
        ? c.vpnStatus.transport.replaceAll('Wi-Fi', 'Wi-Fi')
        : 'آنلاین';

    return Column(
      children: [
        // 1. Borderless Header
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
                  'اتصال و کنترل کلاس',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 17,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              StatusPill(
                label: '${cfg.label} • $transportShort',
                color: p.textSecondary,
                dotColor: rt.isConnected ? p.success : p.accent,
                bgColor: p.cardBg,
                borderColor: p.cardBorder,
                showDot: true,
                compact: true,
              ),
            ],
          ),
        ),

        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
            children: [
              // 2. Room URL & Connect Section
              GlassCard(
                palette: p,
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'لینک اتاق ادوبی کانکت',
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 14.5,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _urlCtrl,
                      textDirection: TextDirection.ltr,
                      onChanged: (v) {
                        c.updateAccountRoomConfig(cfg.id, roomUrl: v);
                        setState(() {});
                      },
                      decoration: InputDecoration(
                        hintText: 'https://vadavc.../room/?session=...',
                        suffixIcon: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            TextButton(
                              onPressed: _pasteUrl,
                              style: TextButton.styleFrom(
                                padding: const EdgeInsets.symmetric(horizontal: 10),
                                minimumSize: const Size(0, 34),
                              ),
                              child: Text(
                                'جای‌گذاری',
                                style: TextStyle(
                                  color: p.accent,
                                  fontSize: 12,
                                  fontWeight: FontWeight.w800,
                                ),
                              ),
                            ),
                            if (_urlCtrl.text.isNotEmpty)
                              TextButton(
                                onPressed: () {
                                  _urlCtrl.clear();
                                  c.updateAccountRoomConfig(cfg.id, roomUrl: '');
                                  setState(() {});
                                },
                                style: TextButton.styleFrom(
                                  padding: const EdgeInsets.symmetric(horizontal: 8),
                                  minimumSize: const Size(0, 34),
                                ),
                                child: Text(
                                  'پاک',
                                  style: TextStyle(color: p.textMuted, fontSize: 12),
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 8),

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

              // 3. Hero Background Auto-Connect Timer Section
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

                    // Large Crisp White Tabular Countdown with Solar Gold Colons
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
                              TextSpan(
                                text: ' : ',
                                style: TextStyle(color: p.accent),
                              ),
                              TextSpan(text: mm),
                              TextSpan(
                                text: ' : ',
                                style: TextStyle(color: p.accent),
                              ),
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
                        } else {
                          c.updateAccountRoomConfig(cfg.id, roomUrl: _urlCtrl.text.trim());
                          final err = await c.startTimer(cfg.id);
                          if (err != null && context.mounted) {
                            ScaffoldMessenger.of(context)
                                .showSnackBar(SnackBar(content: Text(err)));
                          }
                        }
                      },
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 12),

              // 4. Grouped Bot Controls Card (Auto-Repeat + One-Time Greeting)
              GlassCard(
                palette: p,
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // Row 1: Auto-Repeat Bot
                    Row(
                      children: [
                        Expanded(
                          child: GestureDetector(
                            behavior: HitTestBehavior.opaque,
                            onTap: () => setState(() => _showRepeatConfig = !_showRepeatConfig),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Row(
                                  children: [
                                    Text(
                                      'ربات تکرار خودکار',
                                      style: TextStyle(
                                        color: p.textPrimary,
                                        fontSize: 14.5,
                                        fontWeight: FontWeight.w800,
                                      ),
                                    ),
                                    const SizedBox(width: 4),
                                    Icon(
                                      _showRepeatConfig
                                          ? Icons.keyboard_arrow_up_rounded
                                          : Icons.keyboard_arrow_down_rounded,
                                      size: 17,
                                      color: p.textMuted,
                                    ),
                                  ],
                                ),
                                const SizedBox(height: 3),
                                Text(
                                  '${toPersianDigits(cfg.repeatCount)} تکرار • ${toPersianDigits(cfg.repeatWindow)} ثانیه • ${toPersianDigits(cfg.repeatCooldown)}ث مکث',
                                  style: TextStyle(color: p.textMuted, fontSize: 12),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(width: 12),
                        MinimalSwitch(
                          palette: p,
                          value: cfg.autoRepeat,
                          onChanged: (v) {
                            c.updateAccountRoomConfig(cfg.id, autoRepeat: v);
                            if (v) setState(() => _showRepeatConfig = true);
                            showActionToast(
                              context,
                              p,
                              v ? 'ربات پیام خودکار روشن و ذخیره شد' : 'ربات پیام خودکار خاموش شد',
                              isSuccess: v,
                            );
                          },
                        ),
                      ],
                    ),

                    if (_showRepeatConfig) ...[
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: GlassPillButton(
                              palette: p,
                              radius: 12,
                              height: 38,
                              label: '${toPersianDigits(cfg.repeatCount)} تکرار',
                              onPressed: () => _pickNumber(
                                title: 'حداقل تعداد تکرار برای ارسال خودکار',
                                presets: const [2, 3, 4, 5, 6, 8, 10],
                                current: cfg.repeatCount,
                                suffix: 'تکرار',
                                onPick: (v) {
                                  c.updateAccountRoomConfig(cfg.id, repeatCount: v);
                                  showActionToast(
                                    context,
                                    p,
                                    'حداقل تکرار روی ${toPersianDigits(v)} بار ذخیره شد',
                                  );
                                },
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: GlassPillButton(
                              palette: p,
                              radius: 12,
                              height: 38,
                              label: '${toPersianDigits(cfg.repeatWindow)} ثانیه',
                              onPressed: () => _pickNumber(
                                title: 'بازه زمانی شمارش تکرارها',
                                presets: const [15, 30, 45, 60, 90, 120, 180],
                                current: cfg.repeatWindow,
                                suffix: 'ثانیه',
                                onPick: (v) {
                                  c.updateAccountRoomConfig(cfg.id, repeatWindow: v);
                                  showActionToast(
                                    context,
                                    p,
                                    'بازه شمارش روی ${toPersianDigits(v)} ثانیه ذخیره شد',
                                  );
                                },
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: GlassPillButton(
                              palette: p,
                              radius: 12,
                              height: 38,
                              label: '${toPersianDigits(cfg.repeatCooldown)}ث مکث',
                              onPressed: () => _pickNumber(
                                title: 'مدت مکث پس از هر ارسال خودکار',
                                presets: const [30, 60, 90, 120, 180, 300],
                                current: cfg.repeatCooldown,
                                suffix: 'ثانیه مکث',
                                onPick: (v) {
                                  c.updateAccountRoomConfig(cfg.id, repeatCooldown: v);
                                  showActionToast(
                                    context,
                                    p,
                                    'مدت مکث روی ${toPersianDigits(v)} ثانیه ذخیره شد',
                                  );
                                },
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              'فقط شمارش کاربران مجزا',
                              style: TextStyle(
                                color: p.textSecondary,
                                fontSize: 12.5,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                          MinimalSwitch(
                            palette: p,
                            value: cfg.repeatDistinctUsers,
                            onChanged: (v) {
                              c.updateAccountRoomConfig(cfg.id, repeatDistinctUsers: v);
                              showActionToast(
                                context,
                                p,
                                v
                                    ? 'فیلتر فقط کاربران مجزا فعال شد'
                                    : 'فیلتر فقط کاربران مجزا غیرفعال شد',
                                isSuccess: v,
                              );
                            },
                          ),
                        ],
                      ),
                    ],

                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 14),
                      child: Divider(height: 1, color: p.hairline),
                    ),

                    // Row 2: One-Time Greeting
                    Row(
                      children: [
                        Expanded(
                          child: GestureDetector(
                            behavior: HitTestBehavior.opaque,
                            onTap: () =>
                                setState(() => _showGreetingEditor = !_showGreetingEditor),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'پیام ورود یک‌بار',
                                  style: TextStyle(
                                    color: p.textPrimary,
                                    fontSize: 14.5,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                                const SizedBox(height: 3),
                                Text(
                                  cfg.greetingText.trim().isNotEmpty
                                      ? cfg.greetingText.trim()
                                      : 'سلام خسته نباشید',
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: TextStyle(color: p.textMuted, fontSize: 12),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(width: 12),
                        MinimalSwitch(
                          palette: p,
                          value: cfg.greetingEnabled,
                          onChanged: (v) {
                            c.updateAccountRoomConfig(cfg.id, greetingEnabled: v);
                            if (v) setState(() => _showGreetingEditor = true);
                            showActionToast(
                              context,
                              p,
                              v
                                  ? 'پیام ورود خودکار روشن و ذخیره شد'
                                  : 'پیام ورود خودکار خاموش شد',
                              isSuccess: v,
                            );
                          },
                        ),
                      ],
                    ),

                    if (_showGreetingEditor || cfg.greetingEnabled) ...[
                      const SizedBox(height: 10),
                      TextField(
                        controller: _greetingCtrl,
                        onChanged: (v) => c.updateAccountRoomConfig(cfg.id, greetingText: v),
                        decoration: const InputDecoration(
                          hintText: 'سلام خسته نباشید',
                          isDense: true,
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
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
              child: Icon(Icons.add_rounded, size: 14, color: palette.textSecondary),
            ),
          ),
        ],
      ),
    );
  }
}
