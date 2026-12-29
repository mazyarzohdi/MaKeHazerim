import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../app_controller.dart';
import '../theme/app_theme.dart';
import 'glass_widgets.dart';

/// Shared, always-visible Auto-Repeat Bot + One-Time Greeting control panel.
/// Reused across:
/// 1) Live Chat Quick Bot Bottom Sheet (1-tap from chat)
/// 2) Connection Screen -> Tab 0 («ربات پیام خودکار»)
/// 3) Settings Screen -> Category «ربات چت» (and «همه»)
class BotControlsSection extends StatefulWidget {
  const BotControlsSection({
    super.key,
    required this.controller,
    required this.palette,
    this.showAccountSelector = false,
  });

  final AppController controller;
  final AppPalette palette;
  final bool showAccountSelector;

  @override
  State<BotControlsSection> createState() => _BotControlsSectionState();
}

class _BotControlsSectionState extends State<BotControlsSection> {
  final TextEditingController _greetingCtrl = TextEditingController();
  String _boundAccId = '';

  static const List<String> _greetingPresets = [
    'سلام استاد خسته نباشید',
    'سلام وقت بخیر',
    'سلام، حاضرم',
  ];

  void _syncGreetingField() {
    final rt = widget.controller.activeRuntime;
    if (_boundAccId != rt.config.id) {
      _boundAccId = rt.config.id;
      _greetingCtrl.text = rt.config.greetingText;
    } else if (_greetingCtrl.text != rt.config.greetingText &&
        !FocusScope.of(context).hasFocus) {
      _greetingCtrl.text = rt.config.greetingText;
    }
  }

  @override
  void dispose() {
    _greetingCtrl.dispose();
    super.dispose();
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
        for (final v in presets)
          (value: v, label: '${toPersianDigits(v)} $suffix', subtitle: null),
      ],
    );
    if (chosen != null) onPick(chosen);
  }

  @override
  Widget build(BuildContext context) {
    _syncGreetingField();
    final c = widget.controller;
    final p = widget.palette;
    final rt = c.activeRuntime;
    final cfg = rt.config;
    final rs = rt.repeatLiveStatus;
    final state = (rs['state'] ?? '').toString();

    String? liveHint;
    if (cfg.autoRepeat && state == 'counting') {
      final cnt = (rs['count'] as num?)?.toInt() ?? 0;
      final thr = (rs['threshold'] as num?)?.toInt() ?? cfg.repeatCount;
      final txt = (rs['text'] ?? '').toString();
      final shortTxt = txt.length > 18 ? '${txt.substring(0, 17)}…' : txt;
      liveHint =
          'در حال شمارش «$shortTxt»: ${toPersianDigits(cnt)} از ${toPersianDigits(thr)}';
    } else if (cfg.autoRepeat &&
        state == 'cooldown' &&
        ((rs['cooldown_remaining'] as num?)?.toInt() ?? 0) > 0) {
      liveHint =
          'در حالت مکث پس از ارسال (${toPersianDigits((rs['cooldown_remaining'] as num).toInt())} ثانیه)';
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (widget.showAccountSelector) ...[
          Row(
            children: [
              Text(
                'تنظیمات ربات برای:',
                style: TextStyle(
                  color: p.textSecondary,
                  fontSize: 12.5,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(width: 8),
              GestureDetector(
                onTap: () => showAccountSwitcherSheet(context, controller: c, palette: p),
                child: Container(
                  height: 32,
                  padding: const EdgeInsets.symmetric(horizontal: 11),
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.accentBorder.withValues(alpha: 0.55)),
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
                      Text(
                        cfg.label,
                        style: TextStyle(
                          color: p.textPrimary,
                          fontSize: 12,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      const SizedBox(width: 3),
                      Icon(Icons.keyboard_arrow_down_rounded, size: 16, color: p.textMuted),
                    ],
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
        ],

        // Card 1: Auto-Repeat Bot (Always visible, zero hidden chevron!)
        GlassCard(
          palette: p,
          borderColor: cfg.autoRepeat ? p.accentBorder.withValues(alpha: 0.55) : p.cardBorder,
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    width: 36,
                    height: 36,
                    decoration: BoxDecoration(
                      color: cfg.autoRepeat ? p.accentBg : p.inputBg,
                      borderRadius: BorderRadius.circular(11),
                    ),
                    child: Icon(
                      Icons.repeat_rounded,
                      size: 19,
                      color: cfg.autoRepeat ? p.accent : p.textMuted,
                    ),
                  ),
                  const SizedBox(width: 11),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'ربات تکرار خودکار',
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 14.5,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          'وقتی پیامی توسط چند نفر تکرار شود، خودکار می‌فرستد',
                          style: TextStyle(color: p.textMuted, fontSize: 11.5),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 10),
                  MinimalSwitch(
                    palette: p,
                    value: cfg.autoRepeat,
                    onChanged: (v) {
                      c.updateAccountRoomConfig(cfg.id, autoRepeat: v);
                      showActionToast(
                        context,
                        p,
                        v ? 'ربات تکرار خودکار روشن و ذخیره شد' : 'ربات تکرار خودکار خاموش شد',
                        isSuccess: v,
                      );
                    },
                  ),
                ],
              ),

              if (liveHint != null) ...[
                const SizedBox(height: 10),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 7),
                  decoration: BoxDecoration(
                    color: p.accentBg,
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: p.accentBorder.withValues(alpha: 0.45)),
                  ),
                  child: Row(
                    children: [
                      Icon(Icons.bolt_rounded, size: 15, color: p.accent),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          liveHint,
                          style: TextStyle(
                            color: p.accentSoft,
                            fontSize: 11.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ],

              const SizedBox(height: 14),

              // 3 Clearly Labeled Numeric Cards (Always visible & tappable!)
              Row(
                children: [
                  Expanded(
                    child: _BotMetricTile(
                      palette: p,
                      label: 'حداقل تکرار',
                      value:
                          '${toPersianDigits(cfg.repeatCount)} ${cfg.repeatDistinctUsers ? 'نفر' : 'بار'}',
                      highlighted: cfg.autoRepeat,
                      onTap: () => _pickNumber(
                        title: 'حداقل تعداد تکرار برای ارسال خودکار',
                        presets: const [2, 3, 4, 5, 6, 8, 10],
                        current: cfg.repeatCount,
                        suffix: cfg.repeatDistinctUsers ? 'نفر' : 'بار',
                        onPick: (v) {
                          c.updateAccountRoomConfig(cfg.id, repeatCount: v);
                          showActionToast(
                            context,
                            p,
                            'حداقل تکرار روی ${toPersianDigits(v)} ذخیره شد',
                          );
                        },
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: _BotMetricTile(
                      palette: p,
                      label: 'بازه زمانی',
                      value: '${toPersianDigits(cfg.repeatWindow)} ثانیه',
                      highlighted: cfg.autoRepeat,
                      onTap: () => _pickNumber(
                        title: 'بازه زمانی شمارش تکرارها',
                        presets: const [15, 30, 45, 60, 90, 120, 180, 300, 600],
                        current: cfg.repeatWindow,
                        suffix: 'ثانیه',
                        onPick: (v) {
                          c.updateAccountRoomConfig(cfg.id, repeatWindow: v);
                          showActionToast(
                            context,
                            p,
                            'بازه زمانی روی ${toPersianDigits(v)} ثانیه ذخیره شد',
                          );
                        },
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: _BotMetricTile(
                      palette: p,
                      label: 'مکث ارسال',
                      value: cfg.repeatCooldown == 0
                          ? 'بدون مکث'
                          : '${toPersianDigits(cfg.repeatCooldown)} ثانیه',
                      highlighted: cfg.autoRepeat,
                      onTap: () => _pickNumber(
                        title: 'مدت مکث پس از هر ارسال خودکار',
                        presets: const [0, 30, 60, 90, 120, 180, 300],
                        current: cfg.repeatCooldown,
                        suffix: 'ثانیه',
                        onPick: (v) {
                          c.updateAccountRoomConfig(cfg.id, repeatCooldown: v);
                          showActionToast(
                            context,
                            p,
                            v == 0
                                ? 'مکث ارسال غیرفعال شد'
                                : 'مکث ارسال روی ${toPersianDigits(v)} ثانیه ذخیره شد',
                          );
                        },
                      ),
                    ),
                  ),
                ],
              ),

              const SizedBox(height: 14),
              Divider(height: 1, color: p.hairline),
              const SizedBox(height: 12),

              // Distinct Users Row
              Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'فقط کاربران مختلف',
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 13,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          'پیام‌های پشت‌سرهم یک نفر را فقط یک‌بار می‌شمارد',
                          style: TextStyle(color: p.textMuted, fontSize: 11),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 10),
                  MinimalSwitch(
                    palette: p,
                    value: cfg.repeatDistinctUsers,
                    onChanged: (v) {
                      c.updateAccountRoomConfig(cfg.id, repeatDistinctUsers: v);
                      showActionToast(
                        context,
                        p,
                        v
                            ? 'فیلتر فقط کاربران مختلف فعال شد'
                            : 'شمارش تمام پیام‌ها فعال شد',
                        isSuccess: v,
                      );
                    },
                  ),
                ],
              ),
            ],
          ),
        ),

        const SizedBox(height: 12),

        // Card 2: One-Time Greeting (Always clear with quick presets + reset)
        GlassCard(
          palette: p,
          borderColor:
              cfg.greetingEnabled ? p.accentBorder.withValues(alpha: 0.55) : p.cardBorder,
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    width: 36,
                    height: 36,
                    decoration: BoxDecoration(
                      color: cfg.greetingEnabled ? p.accentBg : p.inputBg,
                      borderRadius: BorderRadius.circular(11),
                    ),
                    child: Icon(
                      Icons.waving_hand_outlined,
                      size: 19,
                      color: cfg.greetingEnabled ? p.accent : p.textMuted,
                    ),
                  ),
                  const SizedBox(width: 11),
                  Expanded(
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
                        const SizedBox(height: 2),
                        Text(
                          'به‌محض ورود به کلاس یک‌بار ارسال می‌شود',
                          style: TextStyle(color: p.textMuted, fontSize: 11.5),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 10),
                  MinimalSwitch(
                    palette: p,
                    value: cfg.greetingEnabled,
                    onChanged: (v) {
                      c.updateAccountRoomConfig(cfg.id, greetingEnabled: v);
                      showActionToast(
                        context,
                        p,
                        v ? 'پیام ورود خودکار روشن و ذخیره شد' : 'پیام ورود خودکار خاموش شد',
                        isSuccess: v,
                      );
                    },
                  ),
                ],
              ),
              const SizedBox(height: 12),
              TextField(
                controller: _greetingCtrl,
                onChanged: (v) => c.updateAccountRoomConfig(cfg.id, greetingText: v),
                decoration: const InputDecoration(
                  labelText: 'متن پیام ورود',
                  hintText: 'سلام استاد خسته نباشید',
                  isDense: true,
                ),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final preset in _greetingPresets)
                    GestureDetector(
                      onTap: () {
                        HapticFeedback.selectionClick();
                        _greetingCtrl.text = preset;
                        _greetingCtrl.selection =
                            TextSelection.collapsed(offset: preset.length);
                        c.updateAccountRoomConfig(cfg.id, greetingText: preset);
                        showActionToast(context, p, 'متن پیام ورود ذخیره شد');
                      },
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                        decoration: BoxDecoration(
                          color: cfg.greetingText.trim() == preset ? p.accentBg : p.inputBg,
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(
                            color: cfg.greetingText.trim() == preset
                                ? p.accentBorder
                                : p.cardBorder,
                          ),
                        ),
                        child: Text(
                          preset,
                          style: TextStyle(
                            color: cfg.greetingText.trim() == preset
                                ? p.accentSoft
                                : p.textSecondary,
                            fontSize: 11.5,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                ],
              ),
              if (rt.isConnected && cfg.greetingEnabled) ...[
                const SizedBox(height: 10),
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: TextButton.icon(
                    style: TextButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                      minimumSize: const Size(0, 32),
                    ),
                    onPressed: () {
                      HapticFeedback.selectionClick();
                      c.resetAccountGreeting(cfg.id);
                      showActionToast(context, p, 'سابقه پیام ورود این جلسه بازنشانی شد');
                    },
                    icon: Icon(Icons.restart_alt_rounded, size: 16, color: p.accent),
                    label: Text(
                      'بازنشانی سابقه ارسال در این جلسه',
                      style: TextStyle(
                        color: p.accentSoft,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}

class _BotMetricTile extends StatelessWidget {
  const _BotMetricTile({
    required this.palette,
    required this.label,
    required this.value,
    required this.highlighted,
    required this.onTap,
  });

  final AppPalette palette;
  final String label;
  final String value;
  final bool highlighted;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: highlighted ? palette.accentBg.withValues(alpha: 0.6) : palette.inputBg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(13),
        side: BorderSide(
          color: highlighted
              ? palette.accentBorder.withValues(alpha: 0.55)
              : palette.cardBorder,
        ),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(13),
        onTap: () {
          HapticFeedback.selectionClick();
          onTap();
        },
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 10),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                label,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: palette.textMuted,
                  fontSize: 10.5,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 5),
              FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(
                  value,
                  style: TextStyle(
                    color: highlighted ? palette.accentSoft : palette.textPrimary,
                    fontSize: 13,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Thumb-zone Quick Bot Bottom Sheet opened with 1 tap from the Live Chat quick bar.
void showQuickBotSheet(
  BuildContext context, {
  required AppController controller,
  required AppPalette palette,
  VoidCallback? onOpenConnectionTab,
}) {
  HapticFeedback.lightImpact();
  showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: palette.bgElevated,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
    ),
    builder: (ctx) => ListenableBuilder(
      listenable: controller,
      builder: (ctx, _) => SafeArea(
        top: false,
        child: Padding(
          padding: EdgeInsets.only(
            bottom: MediaQuery.viewInsetsOf(ctx).bottom,
          ),
          child: ConstrainedBox(
            constraints: BoxConstraints(
              maxHeight: MediaQuery.sizeOf(ctx).height * 0.82,
            ),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const SizedBox(height: 10),
                Container(
                  width: 40,
                  height: 4,
                  decoration: BoxDecoration(
                    color: palette.textMuted.withValues(alpha: 0.35),
                    borderRadius: BorderRadius.circular(999),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
                  child: Row(
                    children: [
                      Icon(Icons.smart_toy_rounded, color: palette.accent, size: 21),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          'تنظیمات سریع ربات چت',
                          style: TextStyle(
                            color: palette.textPrimary,
                            fontSize: 15.5,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      if (onOpenConnectionTab != null)
                        TextButton.icon(
                          onPressed: () {
                            Navigator.of(ctx).pop();
                            onOpenConnectionTab();
                          },
                          icon: Icon(Icons.link_rounded, size: 15, color: palette.accent),
                          label: Text(
                            'اتصال و تایمر',
                            style: TextStyle(
                              color: palette.accent,
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
                Flexible(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 20),
                    child: BotControlsSection(
                      controller: controller,
                      palette: palette,
                      showAccountSelector: true,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    ),
  );
}
