import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 2: Connection, Background Timer, Auto-Repeat Bot & One-Time Greeting
/// Redesigned to exact Nano Banana visual clarity with compact inline pill controls.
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

  void _syncFields() {
    final rt = widget.controller.activeRuntime;
    if (_boundAccId != rt.config.id) {
      _boundAccId = rt.config.id;
      _urlCtrl.text = rt.config.roomUrl;
      _sessionCtrl.text = rt.config.sessionOverride;
      _greetingCtrl.text = rt.config.greetingText;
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
    final displayCountdown = timerRunning
        ? formatCountdown(rt.timerRemainingSeconds)
        : formatCountdown(rt.timerHours * 3600 + rt.timerMinutes * 60 + rt.timerSeconds);

    return Column(
      children: [
        // Clean Purpose-Built Header (exact match to Nano Banana Screen 2)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
          child: Row(
            children: [
              FrostedIconButton(
                palette: p,
                icon: Icons.arrow_forward_rounded,
                tooltip: 'بازگشت به چت',
                size: 40,
                onTap: widget.onBack,
              ),
              const SizedBox(width: 10),
              BrandLogoBadge(palette: p, size: 36),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'اتصال و کنترل هوشمند',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: p.textPrimary, fontSize: 16.5, fontWeight: FontWeight.w800),
                ),
              ),
              StatusPill(
                label: cfg.label,
                color: p.accentSoft,
                bgColor: p.accentBg,
                showDot: true,
                compact: true,
              ),
            ],
          ),
        ),

        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 24),
            children: [
              // 1. Room URL & Connect Card
              GlassCard(
                palette: p,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'لینک اتاق ادوبی کانکت',
                            style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                          ),
                        ),
                        StatusPill(
                          label: c.vpnStatus.transport.isNotEmpty ? c.vpnStatus.transport : 'شبکه آماده',
                          color: p.success,
                          bgColor: p.successBg,
                          showDot: true,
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
                              child: Text('جای‌گذاری', style: TextStyle(color: p.accent, fontSize: 12, fontWeight: FontWeight.w700)),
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
                                child: Text('پاک', style: TextStyle(color: p.textMuted, fontSize: 12)),
                              ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 10),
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
                            _obscureSession ? Icons.visibility_off_outlined : Icons.visibility_outlined,
                            size: 20,
                            color: p.textMuted,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 14),
                    PrimaryGlowButton(
                      palette: p,
                      label: (rt.isConnected || rt.isBusyConnecting)
                          ? 'قطع اتصال کلاس'
                          : 'اتصال به کلاس',
                      icon: (rt.isConnected || rt.isBusyConnecting)
                          ? Icons.power_off_rounded
                          : Icons.power_settings_new_rounded,
                      danger: rt.isConnected || rt.isBusyConnecting,
                      onPressed: _toggleConnect,
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 12),

              // 2. Background Auto-Connect Timer Card (exact match to Screen 2)
              GlassCard(
                palette: p,
                glow: timerRunning,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'تایمر اتصال خودکار (پس‌زمینه)',
                            style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                          ),
                        ),
                        if (timerRunning)
                          StatusPill(
                            label: 'فعال',
                            color: p.accentSoft,
                            bgColor: p.accentBg,
                            showDot: true,
                            compact: true,
                          ),
                      ],
                    ),
                    const SizedBox(height: 14),
                    Center(
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 26, vertical: 10),
                        decoration: BoxDecoration(
                          color: p.inputBg,
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(
                            color: timerRunning ? p.accentBorder : p.inputBorder,
                          ),
                        ),
                        child: Text(
                          toPersianDigits(displayCountdown.replaceAll(':', ' : ')),
                          textDirection: TextDirection.ltr,
                          style: TextStyle(
                            color: p.accent,
                            fontSize: 28,
                            fontWeight: FontWeight.w800,
                            letterSpacing: 1.5,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 14),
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
                    const SizedBox(height: 14),
                    GlassPillButton(
                      palette: p,
                      expand: true,
                      height: 46,
                      radius: 14,
                      active: !timerRunning,
                      color: timerRunning ? p.danger : p.accentSoft,
                      bgColor: timerRunning ? p.dangerBg : p.accentBg,
                      borderColor: timerRunning ? p.dangerBorder : p.accentBorder,
                      label: timerRunning ? 'لغو تایمر خودکار' : 'شروع تایمر خودکار',
                      onPressed: () async {
                        if (timerRunning) {
                          await c.cancelTimer(cfg.id);
                        } else {
                          c.updateAccountRoomConfig(cfg.id, roomUrl: _urlCtrl.text.trim());
                          final err = await c.startTimer(cfg.id);
                          if (err != null && context.mounted) {
                            ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(err)));
                          }
                        }
                      },
                    ),
                    const SizedBox(height: 6),
                    Center(
                      child: Text(
                        'اجرا در سرویس پس‌زمینه اندروید (حتی با صفحه خاموش)',
                        style: TextStyle(color: p.textMuted, fontSize: 11),
                      ),
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 12),

              // 3. Auto-Repeat Bot Card (sleek tappable 3-pill strip like Screen 2!)
              GlassCard(
                palette: p,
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
                                'ربات تکرار خودکار',
                                style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                              ),
                              Text(
                                'ارسال خودکار متن پیام تکراری در چت همگانی',
                                style: TextStyle(color: p.textMuted, fontSize: 11.5),
                              ),
                            ],
                          ),
                        ),
                        Switch(
                          value: cfg.autoRepeat,
                          onChanged: (v) => c.updateAccountRoomConfig(cfg.id, autoRepeat: v),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        Expanded(
                          child: GlassPillButton(
                            palette: p,
                            radius: 13,
                            height: 42,
                            label: '${toPersianDigits(cfg.repeatCount)} تکرار',
                            onPressed: () => _pickNumber(
                              title: 'حداقل تعداد تکرار برای ارسال خودکار',
                              presets: const [2, 3, 4, 5, 6, 8, 10],
                              current: cfg.repeatCount,
                              suffix: 'تکرار',
                              onPick: (v) => c.updateAccountRoomConfig(cfg.id, repeatCount: v),
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: GlassPillButton(
                            palette: p,
                            radius: 13,
                            height: 42,
                            label: '${toPersianDigits(cfg.repeatWindow)} ثانیه',
                            onPressed: () => _pickNumber(
                              title: 'بازه زمانی شمارش تکرارها',
                              presets: const [15, 30, 45, 60, 90, 120, 180],
                              current: cfg.repeatWindow,
                              suffix: 'ثانیه',
                              onPick: (v) => c.updateAccountRoomConfig(cfg.id, repeatWindow: v),
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: GlassPillButton(
                            palette: p,
                            radius: 13,
                            height: 42,
                            label: '${toPersianDigits(cfg.repeatCooldown)}ث مکث',
                            onPressed: () => _pickNumber(
                              title: 'مدت مکث پس از هر ارسال خودکار',
                              presets: const [30, 60, 90, 120, 180, 300],
                              current: cfg.repeatCooldown,
                              suffix: 'ثانیه مکث',
                              onPick: (v) => c.updateAccountRoomConfig(cfg.id, repeatCooldown: v),
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'فقط شمارش کاربران مجزا',
                            style: TextStyle(color: p.textSecondary, fontSize: 12.5, fontWeight: FontWeight.w600),
                          ),
                        ),
                        Switch(
                          value: cfg.repeatDistinctUsers,
                          onChanged: (v) => c.updateAccountRoomConfig(cfg.id, repeatDistinctUsers: v),
                        ),
                      ],
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 12),

              // 4. One-Time Greeting Card
              GlassCard(
                palette: p,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'پیام ورود یک‌بار',
                            style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                          ),
                        ),
                        Switch(
                          value: cfg.greetingEnabled,
                          onChanged: (v) => c.updateAccountRoomConfig(cfg.id, greetingEnabled: v),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    TextField(
                      controller: _greetingCtrl,
                      onChanged: (v) => c.updateAccountRoomConfig(cfg.id, greetingText: v),
                      decoration: const InputDecoration(
                        hintText: 'سلام خسته نباشید',
                      ),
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
      height: 42,
      padding: const EdgeInsets.symmetric(horizontal: 4),
      decoration: BoxDecoration(
        color: palette.inputBg,
        borderRadius: BorderRadius.circular(13),
        border: Border.all(color: palette.inputBorder),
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
              child: Icon(Icons.remove_rounded, size: 15, color: palette.textMuted),
            ),
          ),
          Expanded(
            child: FittedBox(
              fit: BoxFit.scaleDown,
              child: Text(
                valueText,
                style: TextStyle(color: palette.textPrimary, fontSize: 12, fontWeight: FontWeight.w700),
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
              child: Icon(Icons.add_rounded, size: 15, color: palette.accent),
            ),
          ),
        ],
      ),
    );
  }
}
