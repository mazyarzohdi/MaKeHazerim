import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../data/services/gemini_live_service.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 9: Settings & Permissions — Obsidian Calm & Solar Gold minimalist redesign.
/// Features borderless header with conditional top-left Vadana login pill, smart collapsible
/// Android permissions summary banner, and clean iOS-style grouped lists with MinimalSwitch.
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
  bool _showApiKeyEditor = false;
  bool _showProxyField = false;
  bool? _permsExpandedOverride;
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
    final allPermsOk = perm.grantedCount >= 4;
    final permsExpanded = _permsExpandedOverride ?? !allPermsOk;
    final hasApiKey = c.geminiApiKey.trim().isNotEmpty;

    return Column(
      children: [
        // 1. Borderless Minimalist Header
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          child: Row(
            children: [
              BrandLogoBadge(palette: p, size: 32),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  'تنظیمات',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    color: p.textPrimary,
                    fontSize: 18,
                    fontWeight: FontWeight.w800,
                  ),
                ),
              ),
              GlassPillButton(
                palette: p,
                height: 34,
                radius: 11,
                bgColor: p.cardBg,
                icon: Icons.analytics_outlined,
                label: 'گزارشات ربات',
                onPressed: widget.onOpenReports,
              ),
              if (!c.hasAnyVadanaLogin) ...[
                const SizedBox(width: 6),
                VadanaLoginButton(controller: c, palette: p),
              ],
            ],
          ),
        ),

        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 2, 16, 36),
            children: [
              // ---------------------------------------------------------------
              // 2. SMART COLLAPSIBLE ANDROID PERMISSIONS BANNER
              // ---------------------------------------------------------------
              Container(
                decoration: BoxDecoration(
                  color: allPermsOk
                      ? (p.isDark ? const Color(0xFF101A15) : p.successBg)
                      : (p.isDark ? const Color(0xFF1A170E) : p.accentBg),
                  borderRadius: BorderRadius.circular(16),
                  border: Border.all(
                    color: allPermsOk
                        ? p.successBorder.withValues(alpha: 0.45)
                        : p.accentBorder.withValues(alpha: 0.48),
                    width: 0.9,
                  ),
                ),
                child: Column(
                  children: [
                    InkWell(
                      borderRadius: BorderRadius.circular(16),
                      onTap: () {
                        HapticFeedback.selectionClick();
                        setState(() => _permsExpandedOverride = !permsExpanded);
                      },
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 13),
                        child: Row(
                          children: [
                            Icon(
                              allPermsOk
                                  ? Icons.verified_user_rounded
                                  : Icons.shield_outlined,
                              color: allPermsOk ? p.success : p.accent,
                              size: 22,
                            ),
                            const SizedBox(width: 11),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    allPermsOk
                                        ? 'تمام ۴ مجوز پس‌زمینه اندروید فعال است'
                                        : '${toPersianDigits(perm.grantedCount)} از ۴ مجوز پس‌زمینه اندروید فعال است',
                                    style: TextStyle(
                                      color: p.textPrimary,
                                      fontSize: 13.5,
                                      fontWeight: FontWeight.w800,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    'باتری، اعلان، آلارم دقیق، میکروفون',
                                    style: TextStyle(color: p.textSecondary, fontSize: 11.5),
                                  ),
                                ],
                              ),
                            ),
                            const SizedBox(width: 8),
                            Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Text(
                                  'مدیریت',
                                  style: TextStyle(
                                    color: p.textSecondary,
                                    fontSize: 12,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                                const SizedBox(width: 2),
                                Icon(
                                  permsExpanded
                                      ? Icons.keyboard_arrow_up_rounded
                                      : Icons.keyboard_arrow_down_rounded,
                                  size: 18,
                                  color: p.textSecondary,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                    if (permsExpanded) ...[
                      Divider(height: 1, indent: 14, endIndent: 14, color: p.hairline),
                      Padding(
                        padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
                        child: Column(
                          children: [
                            _CompactPermRow(
                              palette: p,
                              icon: Icons.battery_charging_full_rounded,
                              label: 'معافیت مصرف باتری (پس‌زمینه)',
                              granted: perm.batteryOptimizationIgnored,
                              onAction: c.requestBatteryExemption,
                            ),
                            Divider(height: 16, color: p.hairline),
                            _CompactPermRow(
                              palette: p,
                              icon: Icons.notifications_none_rounded,
                              label: 'اعلان‌ها و سرویس پایدار',
                              granted: perm.notificationsGranted,
                              onAction: c.requestNotificationsPerm,
                            ),
                            Divider(height: 16, color: p.hairline),
                            _CompactPermRow(
                              palette: p,
                              icon: Icons.alarm_rounded,
                              label: 'آلارم دقیق (ورود سر وقت به کلاس)',
                              granted: perm.exactAlarmGranted,
                              onAction: c.requestExactAlarmPerm,
                            ),
                            Divider(height: 16, color: p.hairline),
                            _CompactPermRow(
                              palette: p,
                              icon: Icons.mic_none_rounded,
                              label: 'میکروفون (گفتگوی صوتی جمنای)',
                              granted: perm.microphoneGranted,
                              onAction: c.requestMicrophonePerm,
                            ),
                            Divider(height: 16, color: p.hairline),
                            Row(
                              children: [
                                Icon(Icons.rocket_launch_outlined,
                                    size: 18, color: p.textSecondary),
                                const SizedBox(width: 9),
                                Expanded(
                                  child: Text(
                                    'اجرای خودکار پس از ریستارت گوشی',
                                    style: TextStyle(
                                      color: p.textPrimary,
                                      fontSize: 12.5,
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                GlassPillButton(
                                  palette: p,
                                  height: 30,
                                  label: 'تنظیمات',
                                  onPressed: c.openOemAutostart,
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ],
                  ],
                ),
              ),

              const SizedBox(height: 20),

              // ---------------------------------------------------------------
              // 3. APPEARANCE & DISPLAY (Grouped iOS-style Section)
              // ---------------------------------------------------------------
              _SectionHeading(label: 'ظاهر و نمایش', palette: p),
              GlassCard(
                palette: p,
                padding: EdgeInsets.zero,
                child: Column(
                  children: [
                    // Theme Mode inline segmented control
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 11),
                      child: Row(
                        children: [
                          Expanded(
                            child: Text(
                              'حالت نمایش',
                              style: TextStyle(
                                color: p.textPrimary,
                                fontSize: 13.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          SizedBox(
                            width: 138,
                            child: PillSegmentedBar(
                              palette: p,
                              height: 34,
                              radius: 10,
                              labels: const ['تیره', 'روشن'],
                              selectedIndex: s.isDark ? 0 : 1,
                              onSelected: (i) => c.updateAppearance(isDark: i == 0),
                            ),
                          ),
                        ],
                      ),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    // Accent Swatches (Solar Gold / Emerald Green)
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                      child: Row(
                        children: [
                          Expanded(
                            child: Text(
                              'رنگ تاکیدی',
                              style: TextStyle(
                                color: p.textPrimary,
                                fontSize: 13.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          _ColorSwatchCircle(
                            color: const Color(0xFFF5C542),
                            selected: s.accentTheme == 'yellow',
                            ringColor: p.textPrimary,
                            tooltip: 'طلایی (پیش‌فرض)',
                            onTap: () => c.updateAppearance(accentTheme: 'yellow'),
                          ),
                          const SizedBox(width: 12),
                          _ColorSwatchCircle(
                            color: const Color(0xFF34D399),
                            selected: s.accentTheme == 'green',
                            ringColor: p.textPrimary,
                            tooltip: 'سبز زمردی',
                            onTap: () => c.updateAppearance(accentTheme: 'green'),
                          ),
                        ],
                      ),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    // Minimal Font Size Row
                    Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
                      child: Row(
                        children: [
                          Expanded(
                            child: Text(
                              'اندازه قلم',
                              style: TextStyle(
                                color: p.textPrimary,
                                fontSize: 13.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          _TextStepButton(
                            label: 'A-',
                            palette: p,
                            onTap: () => c.updateAppearance(fontScale: s.fontScale - 0.05),
                          ),
                          Padding(
                            padding: const EdgeInsets.symmetric(horizontal: 10),
                            child: Text(
                              '${toPersianDigits((s.fontScale * 100).round())}٪',
                              style: TextStyle(
                                color: p.textSecondary,
                                fontSize: 12.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          _TextStepButton(
                            label: 'A+',
                            palette: p,
                            onTap: () => c.updateAppearance(fontScale: s.fontScale + 0.05),
                          ),
                        ],
                      ),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    _GroupedSwitchRow(
                      palette: p,
                      label: 'اعلان و صدای پیام جدید',
                      value: s.notificationsEnabled && s.soundAlert,
                      onChanged: (v) =>
                          c.updateAppearance(notificationsEnabled: v, soundAlert: v),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    _GroupedSwitchRow(
                      palette: p,
                      label: 'اتصال مجدد خودکار هنگام قطعی',
                      value: s.autoReconnect,
                      onChanged: (v) => c.updateAppearance(autoReconnect: v),
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 20),

              // ---------------------------------------------------------------
              // 4. CLASS LIVE VOICE & SHARED MEDIA (Grouped Section)
              // ---------------------------------------------------------------
              _SectionHeading(label: 'صدای زنده و تصاویر کلاس', palette: p),
              GlassCard(
                palette: p,
                padding: EdgeInsets.zero,
                child: Column(
                  children: [
                    _GroupedSwitchRow(
                      palette: p,
                      label: 'صدای زنده کلاس (VoIP)',
                      value: s.voiceEnabled,
                      onChanged: c.setClassVoiceEnabled,
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
                      child: Row(
                        children: [
                          Text(
                            'بلندی صدا',
                            style: TextStyle(
                              color: p.textPrimary,
                              fontSize: 13.5,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Slider(
                              value: s.voiceVolume.clamp(0.0, 1.5),
                              min: 0.0,
                              max: 1.5,
                              divisions: 15,
                              onChanged: s.voiceEnabled ? c.setClassVoiceVolume : null,
                            ),
                          ),
                          SizedBox(
                            width: 42,
                            child: Text(
                              '${toPersianDigits((s.voiceVolume * 100).round())}٪',
                              textAlign: TextAlign.left,
                              style: TextStyle(
                                color: p.textSecondary,
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),
                    _GroupedSwitchRow(
                      palette: p,
                      label: 'پخش صدا فقط از اکانت فعال',
                      value: s.voiceActiveAccountOnly,
                      onChanged: c.setClassVoiceActiveOnly,
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),
                    _GroupedSwitchRow(
                      palette: p,
                      label: 'اشتراک صفحه زنده استاد',
                      value: s.receiveScreenShare,
                      onChanged: c.setReceiveScreenShare,
                    ),
                  ],
                ),
              ),

              const SizedBox(height: 20),

              // ---------------------------------------------------------------
              // 5. GEMINI LIVE ASSISTANT (Grouped Section)
              // ---------------------------------------------------------------
              _SectionHeading(label: 'دستیار Gemini Live', palette: p),
              GlassCard(
                palette: p,
                padding: EdgeInsets.zero,
                child: Column(
                  children: [
                    // Collapsible API Key Row
                    InkWell(
                      borderRadius: const BorderRadius.vertical(top: Radius.circular(18)),
                      onTap: () => setState(() => _showApiKeyEditor = !_showApiKeyEditor),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                        child: Row(
                          children: [
                            Expanded(
                              child: Text(
                                'کلید API جمنای',
                                style: TextStyle(
                                  color: p.textPrimary,
                                  fontSize: 13.5,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            Text(
                              hasApiKey ? 'تنظیم شده ••••' : 'تنظیم نشده',
                              style: TextStyle(
                                color: hasApiKey ? p.textSecondary : p.warn,
                                fontSize: 12.5,
                              ),
                            ),
                            const SizedBox(width: 4),
                            Icon(
                              _showApiKeyEditor
                                  ? Icons.keyboard_arrow_up_rounded
                                  : Icons.chevron_left_rounded,
                              size: 19,
                              color: p.textMuted,
                            ),
                          ],
                        ),
                      ),
                    ),
                    if (_showApiKeyEditor) ...[
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                        child: Row(
                          children: [
                            Expanded(
                              child: TextField(
                                controller: _apiKeyCtrl,
                                textDirection: TextDirection.ltr,
                                obscureText: _obscureKey,
                                decoration: InputDecoration(
                                  hintText: 'AIza...',
                                  isDense: true,
                                  suffixIcon: IconButton(
                                    onPressed: () => setState(() => _obscureKey = !_obscureKey),
                                    icon: Icon(
                                      _obscureKey
                                          ? Icons.visibility_off_outlined
                                          : Icons.visibility_outlined,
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
                              height: 44,
                              radius: 12,
                              label: 'ذخیره',
                              onPressed: () async {
                                final messenger = ScaffoldMessenger.of(context);
                                await c.updateGeminiSettings(
                                  apiKey: _apiKeyCtrl.text,
                                  proxyUrl: _proxyCtrl.text,
                                );
                                if (mounted) {
                                  setState(() => _showApiKeyEditor = false);
                                  messenger.showSnackBar(
                                    const SnackBar(
                                      content: Text('✓ کلید API امن در Android Keystore ذخیره شد.'),
                                    ),
                                  );
                                }
                              },
                            ),
                          ],
                        ),
                      ),
                    ],
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    _GroupedNavRow(
                      palette: p,
                      label: 'مدل Gemini Live',
                      value: s.geminiModel,
                      onTap: () => _pickModel(c, p),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    _GroupedNavRow(
                      palette: p,
                      label: 'صدای دستیار',
                      value: s.geminiVoice,
                      onTap: () => _pickVoice(c, p),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    _GroupedNavRow(
                      palette: p,
                      label: 'سطح تفکر در آزمون',
                      value: s.geminiThinkingLevel,
                      onTap: () => _pickThinking(c, p),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    _GroupedSwitchRow(
                      palette: p,
                      label: 'الزام عبور از VPN (${c.vpnStatus.viaVpn ? 'متصل' : 'مستقیم'})',
                      value: s.geminiRequireVpn,
                      onChanged: (v) => c.updateGeminiSettings(requireVpn: v),
                    ),
                    Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                    InkWell(
                      borderRadius: const BorderRadius.vertical(bottom: Radius.circular(18)),
                      onTap: () => setState(() => _showProxyField = !_showProxyField),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                        child: Row(
                          children: [
                            Expanded(
                              child: Text(
                                'پراکسی محلی (Bypass VPN)',
                                style: TextStyle(
                                  color: p.textPrimary,
                                  fontSize: 13.5,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                            Text(
                              _proxyCtrl.text.trim().isNotEmpty ? _proxyCtrl.text.trim() : 'اختیاری',
                              style: TextStyle(color: p.textMuted, fontSize: 12),
                            ),
                            const SizedBox(width: 4),
                            Icon(
                              _showProxyField
                                  ? Icons.keyboard_arrow_up_rounded
                                  : Icons.chevron_left_rounded,
                              size: 19,
                              color: p.textMuted,
                            ),
                          ],
                        ),
                      ),
                    ),
                    if (_showProxyField)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                        child: TextField(
                          controller: _proxyCtrl,
                          textDirection: TextDirection.ltr,
                          onSubmitted: (v) => c.updateGeminiSettings(proxyUrl: v),
                          decoration: const InputDecoration(
                            hintText: '127.0.0.1:10809',
                            isDense: true,
                          ),
                        ),
                      ),
                  ],
                ),
              ),

              const SizedBox(height: 18),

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

class _SectionHeading extends StatelessWidget {
  const _SectionHeading({required this.label, required this.palette});

  final String label;
  final AppPalette palette;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(4, 0, 4, 9),
      child: Text(
        label,
        style: TextStyle(
          color: palette.textSecondary,
          fontSize: 12.5,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }
}

class _GroupedSwitchRow extends StatelessWidget {
  const _GroupedSwitchRow({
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
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      child: Row(
        children: [
          Expanded(
            child: Text(
              label,
              style: TextStyle(
                color: palette.textPrimary,
                fontSize: 13.5,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
          const SizedBox(width: 12),
          MinimalSwitch(palette: palette, value: value, onChanged: onChanged),
        ],
      ),
    );
  }
}

class _GroupedNavRow extends StatelessWidget {
  const _GroupedNavRow({
    required this.palette,
    required this.label,
    required this.value,
    required this.onTap,
  });

  final AppPalette palette;
  final String label;
  final String value;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        child: Row(
          children: [
            Expanded(
              child: Text(
                label,
                style: TextStyle(
                  color: palette.textPrimary,
                  fontSize: 13.5,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            const SizedBox(width: 8),
            Flexible(
              child: Text(
                value,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: palette.textSecondary, fontSize: 12.5),
              ),
            ),
            const SizedBox(width: 4),
            Icon(Icons.chevron_left_rounded, size: 19, color: palette.textMuted),
          ],
        ),
      ),
    );
  }
}

class _ColorSwatchCircle extends StatelessWidget {
  const _ColorSwatchCircle({
    required this.color,
    required this.selected,
    required this.ringColor,
    required this.tooltip,
    required this.onTap,
  });

  final Color color;
  final bool selected;
  final Color ringColor;
  final String tooltip;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: GestureDetector(
        onTap: () {
          HapticFeedback.selectionClick();
          onTap();
        },
        child: AnimatedContainer(
          duration: const Duration(milliseconds: 160),
          width: 28,
          height: 28,
          padding: const EdgeInsets.all(2.5),
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            border: Border.all(
              color: selected ? ringColor : Colors.transparent,
              width: 1.8,
            ),
          ),
          child: Container(
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
        ),
      ),
    );
  }
}

class _TextStepButton extends StatelessWidget {
  const _TextStepButton({
    required this.label,
    required this.palette,
    required this.onTap,
  });

  final String label;
  final AppPalette palette;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      borderRadius: BorderRadius.circular(8),
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
        child: Directionality(
          textDirection: TextDirection.ltr,
          child: Text(
            label,
            style: TextStyle(
              color: palette.textPrimary,
              fontSize: 13.5,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
      ),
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
        Icon(icon, size: 18, color: granted ? palette.success : palette.accent),
        const SizedBox(width: 9),
        Expanded(
          child: Text(
            label,
            style: TextStyle(
              color: palette.textPrimary,
              fontSize: 12.5,
              fontWeight: FontWeight.w600,
            ),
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
            height: 30,
            radius: 999,
            label: 'فعال‌سازی',
            onPressed: onAction,
          ),
      ],
    );
  }
}
