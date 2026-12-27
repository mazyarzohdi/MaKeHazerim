import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../data/services/gemini_live_service.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 8: Settings & Android Background Permissions Hub
/// Redesigned to exact Nano Banana visual compactness:
/// - Warm amber-bordered compact 1-line Android Permissions Hub at top
/// - 50/50 Dark/Light switcher + yellow/green chips + A-/A+ font stepper
/// - Compact Gemini Live API Key + 3 tappable bottom-sheet selector pills (no clunky dropdowns!)
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onOpenReports,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onOpenReports;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final TextEditingController _apiKeyCtrl = TextEditingController();
  final TextEditingController _proxyCtrl = TextEditingController();
  bool _obscureKey = true;
  bool _showProxyField = false;
  bool _synced = false;

  void _syncOnce() {
    if (_synced) return;
    _synced = true;
    _apiKeyCtrl.text = widget.controller.geminiApiKey;
    _proxyCtrl.text = widget.controller.settings.geminiProxyUrl;
    _showProxyField = _proxyCtrl.text.trim().isNotEmpty;
  }

  @override
  void dispose() {
    _apiKeyCtrl.dispose();
    _proxyCtrl.dispose();
    super.dispose();
  }

  Future<void> _pickModel(AppController c, AppPalette p) async {
    final chosen = await showFrostedPickerSheet<String>(
      context: context,
      palette: p,
      title: 'انتخاب مدل Gemini Live',
      selectedValue: c.settings.geminiModel,
      options: [
        for (final m in geminiModels) (value: m.id, label: m.id, subtitle: m.label),
      ],
    );
    if (chosen != null) await c.updateGeminiSettings(model: chosen);
  }

  Future<void> _pickVoice(AppController c, AppPalette p) async {
    final chosen = await showFrostedPickerSheet<String>(
      context: context,
      palette: p,
      title: 'انتخاب صدای دستیار',
      selectedValue: c.settings.geminiVoice,
      options: [
        for (final v in geminiVoices) (value: v, label: v, subtitle: null),
      ],
    );
    if (chosen != null) await c.updateGeminiSettings(voice: chosen);
  }

  Future<void> _pickThinking(AppController c, AppPalette p) async {
    final chosen = await showFrostedPickerSheet<String>(
      context: context,
      palette: p,
      title: 'سطح تفکر و دقت در آزمون‌ها',
      selectedValue: c.settings.geminiThinkingLevel,
      options: [
        for (final t in geminiThinkingLevels) (value: t.id, label: t.id, subtitle: t.label),
      ],
    );
    if (chosen != null) await c.updateGeminiSettings(thinkingLevel: chosen);
  }

  @override
  Widget build(BuildContext context) {
    _syncOnce();
    final c = widget.controller;
    final p = widget.palette;
    final perm = c.permissions;
    final s = c.settings;

    return Column(
      children: [
        // 1. Clean Purpose-Built Header (exact match to Nano Banana Screen 8)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: Row(
            children: [
              BrandLogoBadge(palette: p, size: 38),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'تنظیمات و مجوزها',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(color: p.textPrimary, fontSize: 17.5, fontWeight: FontWeight.w800),
                ),
              ),
              GlassPillButton(
                palette: p,
                height: 38,
                radius: 12,
                icon: Icons.analytics_outlined,
                label: 'گزارشات ربات',
                onPressed: widget.onOpenReports,
              ),
            ],
          ),
        ),

        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 2, 16, 28),
            children: [
              // ---------------------------------------------------------------
              // CARD 1: ANDROID PERMISSIONS HUB (Compact 1-Line Scannable Rows!)
              // ---------------------------------------------------------------
              GlassCard(
                palette: p,
                glow: perm.grantedCount < 4,
                borderColor: perm.grantedCount < 4 ? p.accentBorder : p.successBorder,
                padding: const EdgeInsets.all(15),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(Icons.shield_outlined, color: p.accent, size: 20),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            'مجوزهای ضروری اندروید (اجرای پس‌زمینه)',
                            style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 3),
                    Text(
                      'برای کارکرد پایدار ربات، تایمر و ورود خودکار به کلاس‌ها فعال کنید',
                      style: TextStyle(color: p.textMuted, fontSize: 11.5),
                    ),
                    const SizedBox(height: 12),

                    _CompactPermRow(
                      palette: p,
                      icon: Icons.battery_charging_full_rounded,
                      label: 'معافیت مصرف باتری (پس‌زمینه)',
                      granted: perm.batteryOptimizationIgnored,
                      onAction: c.requestBatteryExemption,
                    ),
                    Divider(height: 14, color: p.hairline),

                    _CompactPermRow(
                      palette: p,
                      icon: Icons.notifications_none_rounded,
                      label: 'اعلان‌ها و سرویس پایدار',
                      granted: perm.notificationsGranted,
                      onAction: c.requestNotificationsPerm,
                    ),
                    Divider(height: 14, color: p.hairline),

                    _CompactPermRow(
                      palette: p,
                      icon: Icons.alarm_rounded,
                      label: 'آلارم دقیق (ورود سر وقت به کلاس)',
                      granted: perm.exactAlarmGranted,
                      onAction: c.requestExactAlarmPerm,
                    ),
                    Divider(height: 14, color: p.hairline),

                    _CompactPermRow(
                      palette: p,
                      icon: Icons.mic_none_rounded,
                      label: 'میکروفون (گفتگوی صوتی جمنای)',
                      granted: perm.microphoneGranted,
                      onAction: c.requestMicrophonePerm,
                    ),
                    Divider(height: 14, color: p.hairline),

                    Row(
                      children: [
                        Icon(Icons.rocket_launch_outlined, size: 19, color: p.textSecondary),
                        const SizedBox(width: 9),
                        Expanded(
                          child: Text(
                            'اجرای خودکار پس از ریستارت گوشی',
                            style: TextStyle(color: p.textPrimary, fontSize: 13, fontWeight: FontWeight.w600),
                          ),
                        ),
                        const SizedBox(width: 8),
                        GlassPillButton(
                          palette: p,
                          height: 32,
                          label: 'تنظیمات',
                          onPressed: c.openOemAutostart,
                        ),
                      ],
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 12),

              // ---------------------------------------------------------------
              // CARD 2: APPEARANCE & THEME (Exact Screen 8 Layout!)
              // ---------------------------------------------------------------
              GlassCard(
                palette: p,
                padding: const EdgeInsets.all(15),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'ظاهر و تم اپلیکیشن',
                      style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                    ),
                    const SizedBox(height: 12),

                    // 50/50 Dark / Light Segmented Buttons
                    Row(
                      children: [
                        Expanded(
                          child: GlassPillButton(
                            palette: p,
                            height: 40,
                            radius: 12,
                            active: s.isDark,
                            label: 'تیره',
                            onPressed: () => c.updateAppearance(isDark: true),
                          ),
                        ),
                        const SizedBox(width: 10),
                        Expanded(
                          child: GlassPillButton(
                            palette: p,
                            height: 40,
                            radius: 12,
                            active: !s.isDark,
                            label: 'روشن',
                            onPressed: () => c.updateAppearance(isDark: false),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),

                    // Yellow / Green Accent Pills
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        _ColorAccentPill(
                          palette: p,
                          dotColor: const Color(0xFFFACC15),
                          label: 'زرد (پیش‌فرض)',
                          selected: s.accentTheme == 'yellow',
                          onTap: () => c.updateAppearance(accentTheme: 'yellow'),
                        ),
                        _ColorAccentPill(
                          palette: p,
                          dotColor: const Color(0xFF22C55E),
                          label: 'سبز',
                          selected: s.accentTheme == 'green',
                          onTap: () => c.updateAppearance(accentTheme: 'green'),
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),

                    // Sleek A- / A+ Font Size Row (NO clunky slider!)
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'اندازه قلم',
                            style: TextStyle(color: p.textSecondary, fontSize: 13, fontWeight: FontWeight.w600),
                          ),
                        ),
                        GlassPillButton(
                          palette: p,
                          height: 34,
                          radius: 10,
                          label: 'A+',
                          onPressed: () => c.updateAppearance(fontScale: s.fontScale + 0.05),
                        ),
                        Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 12),
                          child: Text(
                            '${toPersianDigits((s.fontScale * 100).round())}٪',
                            style: TextStyle(color: p.textPrimary, fontSize: 13, fontWeight: FontWeight.w800),
                          ),
                        ),
                        GlassPillButton(
                          palette: p,
                          height: 34,
                          radius: 10,
                          label: 'A-',
                          onPressed: () => c.updateAppearance(fontScale: s.fontScale - 0.05),
                        ),
                      ],
                    ),
                    Divider(height: 18, color: p.hairline),
                    _CompactSwitchRow(
                      palette: p,
                      label: 'اعلان و صدای پیام جدید',
                      value: s.notificationsEnabled && s.soundAlert,
                      onChanged: (v) => c.updateAppearance(notificationsEnabled: v, soundAlert: v),
                    ),
                    _CompactSwitchRow(
                      palette: p,
                      label: 'اتصال مجدد خودکار هنگام قطعی',
                      value: s.autoReconnect,
                      onChanged: (v) => c.updateAppearance(autoReconnect: v),
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 12),

              // ---------------------------------------------------------------
              // CARD 3: GEMINI LIVE & VPN ROUTING (Compact Pill Pickers!)
              // ---------------------------------------------------------------
              GlassCard(
                palette: p,
                padding: const EdgeInsets.all(15),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: Text(
                            'تنظیمات Gemini Live (همیشه از VPN)',
                            style: TextStyle(color: p.textPrimary, fontSize: 14.5, fontWeight: FontWeight.w800),
                          ),
                        ),
                        StatusPill(
                          label: c.vpnStatus.viaVpn ? 'VPN فعال' : 'مستقیم',
                          color: c.vpnStatus.viaVpn ? p.success : p.warn,
                          bgColor: c.vpnStatus.viaVpn ? p.successBg : p.warnBg,
                          compact: true,
                        ),
                      ],
                    ),
                    const SizedBox(height: 12),

                    // Inline API Key + Save Button (exact Screen 8!)
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _apiKeyCtrl,
                            textDirection: TextDirection.ltr,
                            obscureText: _obscureKey,
                            decoration: InputDecoration(
                              hintText: 'AIza... (کلید API جمنای)',
                              isDense: true,
                              prefixIcon: Icon(Icons.lock_outline_rounded, size: 18, color: p.success),
                              suffixIcon: IconButton(
                                onPressed: () => setState(() => _obscureKey = !_obscureKey),
                                icon: Icon(
                                  _obscureKey ? Icons.visibility_off_outlined : Icons.visibility_outlined,
                                  size: 18,
                                  color: p.textMuted,
                                ),
                              ),
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        PrimaryGlowButton(
                          palette: p,
                          fullWidth: false,
                          height: 46,
                          radius: 13,
                          label: 'ذخیره',
                          onPressed: () async {
                            final messenger = ScaffoldMessenger.of(context);
                            await c.updateGeminiSettings(
                              apiKey: _apiKeyCtrl.text,
                              proxyUrl: _proxyCtrl.text,
                            );
                            if (mounted) {
                              messenger.showSnackBar(
                                const SnackBar(content: Text('✓ کلید API و تنظیمات با Android Keystore ذخیره شد.')),
                              );
                            }
                          },
                        ),
                      ],
                    ),

                    const SizedBox(height: 12),

                    // 3 Sleek Tappable Bottom-Sheet Selector Pills (Model / Voice / Thinking)
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        GlassPillButton(
                          palette: p,
                          height: 36,
                          icon: Icons.smart_toy_outlined,
                          label: s.geminiModel,
                          onPressed: () => _pickModel(c, p),
                        ),
                        GlassPillButton(
                          palette: p,
                          height: 36,
                          icon: Icons.graphic_eq_rounded,
                          label: s.geminiVoice,
                          onPressed: () => _pickVoice(c, p),
                        ),
                        GlassPillButton(
                          palette: p,
                          height: 36,
                          active: s.geminiThinkingLevel == 'HIGH',
                          icon: Icons.psychology_outlined,
                          label: s.geminiThinkingLevel == 'HIGH'
                              ? 'HIGH (دقیق‌ترین)'
                              : s.geminiThinkingLevel,
                          onPressed: () => _pickThinking(c, p),
                        ),
                      ],
                    ),

                    const SizedBox(height: 10),
                    _CompactSwitchRow(
                      palette: p,
                      label: 'الزام عبور ترافیک جمنای از VPN',
                      value: s.geminiRequireVpn,
                      onChanged: (v) => c.updateGeminiSettings(requireVpn: v),
                    ),

                    // Optional Local Proxy toggle for Bypass-VPN setups
                    InkWell(
                      borderRadius: BorderRadius.circular(10),
                      onTap: () => setState(() => _showProxyField = !_showProxyField),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 4),
                        child: Row(
                          children: [
                            Icon(Icons.lan_outlined, size: 15, color: p.textMuted),
                            const SizedBox(width: 6),
                            Text(
                              'پراکسی محلی اختیاری (حالت Bypass VPN)',
                              style: TextStyle(color: p.textMuted, fontSize: 12, fontWeight: FontWeight.w600),
                            ),
                            const Spacer(),
                            Icon(
                              _showProxyField ? Icons.keyboard_arrow_up_rounded : Icons.keyboard_arrow_down_rounded,
                              size: 18,
                              color: p.textMuted,
                            ),
                          ],
                        ),
                      ),
                    ),
                    if (_showProxyField) ...[
                      const SizedBox(height: 8),
                      TextField(
                        controller: _proxyCtrl,
                        textDirection: TextDirection.ltr,
                        onSubmitted: (v) => c.updateGeminiSettings(proxyUrl: v),
                        decoration: const InputDecoration(
                          hintText: '127.0.0.1:10809',
                          isDense: true,
                        ),
                      ),
                    ],
                  ],
                ),
              ),

              const SizedBox(height: 12),

              // Compact Version Footer
              Center(
                child: Text(
                  '$appNameFa • نسخه اندروید ${toPersianDigits(appVersion)}',
                  style: TextStyle(color: p.textMuted, fontSize: 11.5),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _CompactPermRow extends StatelessWidget {
  const _CompactPermRow({
    required this.palette,
    required this.icon,
    required this.label,
    required this.granted,
    required this.onAction,
  });

  final AppPalette palette;
  final IconData icon;
  final String label;
  final bool granted;
  final VoidCallback onAction;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Icon(icon, size: 19, color: granted ? palette.success : palette.accent),
        const SizedBox(width: 9),
        Expanded(
          child: Text(
            label,
            style: TextStyle(color: palette.textPrimary, fontSize: 13, fontWeight: FontWeight.w600),
          ),
        ),
        const SizedBox(width: 8),
        if (granted)
          StatusPill(
            label: 'فعال ✓',
            color: palette.success,
            bgColor: palette.successBg,
            compact: true,
          )
        else
          PrimaryGlowButton(
            palette: palette,
            fullWidth: false,
            height: 32,
            radius: 999,
            label: 'فعال‌سازی',
            onPressed: onAction,
          ),
      ],
    );
  }
}

class _ColorAccentPill extends StatelessWidget {
  const _ColorAccentPill({
    required this.palette,
    required this.dotColor,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final AppPalette palette;
  final Color dotColor;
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
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        decoration: BoxDecoration(
          color: selected ? palette.accentBg : palette.inputBg,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(
            color: selected ? palette.accent : palette.cardBorder,
            width: selected ? 1.4 : 1,
          ),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 10,
              height: 10,
              decoration: BoxDecoration(color: dotColor, shape: BoxShape.circle),
            ),
            const SizedBox(width: 7),
            Text(
              label,
              style: TextStyle(
                color: selected ? palette.accentSoft : palette.textSecondary,
                fontSize: 12.5,
                fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _CompactSwitchRow extends StatelessWidget {
  const _CompactSwitchRow({
    required this.palette,
    required this.label,
    required this.value,
    required this.onChanged,
  });

  final AppPalette palette;
  final String label;
  final bool value;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(
          child: Text(
            label,
            style: TextStyle(color: palette.textSecondary, fontSize: 13, fontWeight: FontWeight.w600),
          ),
        ),
        Switch(value: value, onChanged: onChanged),
      ],
    );
  }
}
