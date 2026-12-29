import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../data/services/gemini_live_service.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/bot_controls_section.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 9: Categorized Settings & Permissions — Obsidian Calm & Solar Gold redesign.
/// Features a horizontal category filter bar putting «ربات چت» directly inside Settings
/// alongside «عمومی و ظاهر», «شبکه و VPN», «صدا و اسلاید», «دستیار جمنای», and «همه».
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

  static const List<({String id, IconData icon, String label})> _categories = [
    (id: 'bot', icon: Icons.smart_toy_outlined, label: 'ربات چت'),
    (id: 'general', icon: Icons.tune_rounded, label: 'عمومی و ظاهر'),
    (id: 'network', icon: Icons.vpn_lock_rounded, label: 'شبکه و VPN'),
    (id: 'media', icon: Icons.graphic_eq_rounded, label: 'صدا و اسلاید'),
    (id: 'gemini', icon: Icons.auto_awesome_outlined, label: 'دستیار جمنای'),
    (id: 'all', icon: Icons.grid_view_rounded, label: 'همه'),
  ];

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
    if (chosen != null) {
      await c.updateGeminiSettings(model: chosen);
      if (mounted) showActionToast(context, p, 'مدل جمنای روی $chosen ذخیره شد');
    }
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
    if (chosen != null) {
      await c.updateGeminiSettings(voice: chosen);
      if (mounted) showActionToast(context, p, 'صدای دستیار روی $chosen ذخیره شد');
    }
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
    if (chosen != null) {
      await c.updateGeminiSettings(thinkingLevel: chosen);
      if (mounted) showActionToast(context, p, 'سطح تفکر روی $chosen ذخیره شد');
    }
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
    final cat = c.settingsCategory;

    final showBot = cat == 'bot' || cat == 'all';
    final showGeneral = cat == 'general' || cat == 'all';
    final showNetwork = cat == 'network' || cat == 'all';
    final showMedia = cat == 'media' || cat == 'all';
    final showGemini = cat == 'gemini' || cat == 'all';

    return Column(
      children: [
        // 1. Borderless Minimalist Header
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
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

        // 2. Categorized Pill Filter Bar (Ends long unorganized scrolling!)
        SizedBox(
          height: 44,
          child: ListView.separated(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
            itemCount: _categories.length,
            separatorBuilder: (_, _) => const SizedBox(width: 8),
            itemBuilder: (ctx, i) {
              final item = _categories[i];
              final sel = cat == item.id;
              final showWarnDot = item.id == 'general' && !allPermsOk;
              return Material(
                key: Key('settings_cat_${item.id}'),
                color: sel ? p.accentBg : p.cardBg,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(999),
                  side: BorderSide(
                    color: sel ? p.accentBorder : p.cardBorder,
                    width: sel ? 1.05 : 0.85,
                  ),
                ),
                child: InkWell(
                  borderRadius: BorderRadius.circular(999),
                  onTap: () {
                    HapticFeedback.selectionClick();
                    c.setSettingsCategory(item.id);
                  },
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 12),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(
                          item.icon,
                          size: 15,
                          color: sel ? p.accent : p.textSecondary,
                        ),
                        const SizedBox(width: 6),
                        Text(
                          item.label,
                          style: TextStyle(
                            color: sel ? p.accentSoft : p.textPrimary,
                            fontSize: 12,
                            fontWeight: sel ? FontWeight.w800 : FontWeight.w600,
                          ),
                        ),
                        if (showWarnDot) ...[
                          const SizedBox(width: 5),
                          Container(
                            width: 6.5,
                            height: 6.5,
                            decoration: BoxDecoration(
                              color: p.warn,
                              shape: BoxShape.circle,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              );
            },
          ),
        ),

        Expanded(
          child: ListView(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 36),
            children: [
              // Compact 1-row Permissions Reminder when viewing other categories & perms missing
              if (!allPermsOk && !showGeneral) ...[
                Material(
                  color: p.isDark ? const Color(0xFF1A170E) : p.accentBg,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(13),
                    side: BorderSide(color: p.accentBorder.withValues(alpha: 0.45)),
                  ),
                  child: InkWell(
                    borderRadius: BorderRadius.circular(13),
                    onTap: () {
                      HapticFeedback.selectionClick();
                      setState(() => _permsExpandedOverride = true);
                      c.setSettingsCategory('general');
                    },
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 10),
                      child: Row(
                        children: [
                          Icon(Icons.shield_outlined, size: 18, color: p.accent),
                          const SizedBox(width: 9),
                          Expanded(
                            child: Text(
                              '${toPersianDigits(perm.grantedCount)} از ۴ مجوز پس‌زمینه اندروید فعال است',
                              style: TextStyle(
                                color: p.textPrimary,
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          Text(
                            'مدیریت',
                            style: TextStyle(
                              color: p.accent,
                              fontSize: 12,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                          const SizedBox(width: 2),
                          Icon(Icons.chevron_left_rounded, size: 17, color: p.accent),
                        ],
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 14),
              ],

              // ---------------------------------------------------------------
              // CATEGORY 1: CHAT BOT (Direct access inside Settings!)
              // ---------------------------------------------------------------
              if (showBot) ...[
                if (cat == 'all') _SectionHeading(label: 'ربات پیام خودکار و ورود', palette: p),
                BotControlsSection(
                  controller: c,
                  palette: p,
                  showAccountSelector: true,
                ),
                if (cat == 'all') const SizedBox(height: 22),
              ],

              // ---------------------------------------------------------------
              // CATEGORY 2: GENERAL, PERMISSIONS & APPEARANCE
              // ---------------------------------------------------------------
              if (showGeneral) ...[
                _buildPermissionsBanner(c, p, allPermsOk, permsExpanded),
                const SizedBox(height: 18),
                _SectionHeading(label: 'ظاهر و نمایش', palette: p),
                GlassCard(
                  palette: p,
                  padding: EdgeInsets.zero,
                  child: Column(
                    children: [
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
                                onSelected: (i) {
                                  final dark = i == 0;
                                  c.updateAppearance(isDark: dark);
                                  showActionToast(
                                    context,
                                    p,
                                    dark ? 'حالت تیره فعال و ذخیره شد' : 'حالت روشن فعال و ذخیره شد',
                                  );
                                },
                              ),
                            ),
                          ],
                        ),
                      ),
                      Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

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
                              onTap: () {
                                c.updateAppearance(accentTheme: 'yellow');
                                showActionToast(context, p, 'رنگ تم طلایی فعال شد');
                              },
                            ),
                            const SizedBox(width: 12),
                            _ColorSwatchCircle(
                              color: const Color(0xFF34D399),
                              selected: s.accentTheme == 'green',
                              ringColor: p.textPrimary,
                              tooltip: 'سبز زمردی',
                              onTap: () {
                                c.updateAppearance(accentTheme: 'green');
                                showActionToast(context, p, 'رنگ تم سبز زمردی فعال شد');
                              },
                            ),
                          ],
                        ),
                      ),
                      Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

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
                        onChanged: (v) {
                          c.updateAppearance(notificationsEnabled: v, soundAlert: v);
                          showActionToast(
                            context,
                            p,
                            v
                                ? 'اعلان و صدای پیام جدید فعال شد'
                                : 'اعلان و صدای پیام جدید غیرفعال شد',
                            isSuccess: v,
                          );
                        },
                      ),
                      Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                      _GroupedSwitchRow(
                        palette: p,
                        label: 'اتصال مجدد خودکار هنگام قطعی',
                        value: s.autoReconnect,
                        onChanged: (v) {
                          c.updateAppearance(autoReconnect: v);
                          showActionToast(
                            context,
                            p,
                            v
                                ? 'اتصال مجدد خودکار فعال و ذخیره شد'
                                : 'اتصال مجدد خودکار غیرفعال شد',
                            isSuccess: v,
                          );
                        },
                      ),
                      Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),

                      _GroupedNavRow(
                        palette: p,
                        label: 'تعداد تاریخچه چت هنگام اتصال',
                        value: s.historyCount == 0
                            ? 'فقط پیام‌های جدید'
                            : '${toPersianDigits(s.historyCount)} پیام',
                        onTap: () async {
                          final chosen = await showFrostedPickerSheet<int>(
                            context: context,
                            palette: p,
                            title: 'تعداد پیام‌های قدیمی دریافتی از سرور کلاس',
                            selectedValue: s.historyCount,
                            options: const [
                              (value: 0, label: '۰ پیام (فقط پیام‌های جدید)', subtitle: null),
                              (value: 50, label: '۵۰ پیام اخیر', subtitle: null),
                              (value: 100, label: '۱۰۰ پیام اخیر', subtitle: null),
                              (value: 200, label: '۲۰۰ پیام اخیر (پیشنهادی)', subtitle: null),
                              (value: 500, label: '۵۰۰ پیام (حداکثر تاریخچه)', subtitle: null),
                            ],
                          );
                          if (chosen != null) {
                            c.updateAppearance(historyCount: chosen);
                            if (context.mounted) {
                              showActionToast(
                                context,
                                p,
                                chosen == 0
                                    ? 'دریافت تاریخچه روی «فقط پیام‌های جدید» ذخیره شد'
                                    : 'دریافت تاریخچه روی ${toPersianDigits(chosen)} پیام ذخیره شد',
                              );
                            }
                          }
                        },
                      ),
                    ],
                  ),
                ),
                if (cat == 'all') const SizedBox(height: 22),
              ],

              // ---------------------------------------------------------------
              // CATEGORY 3: NETWORK & VPN BYPASS
              // ---------------------------------------------------------------
              if (showNetwork) ...[
                _SectionHeading(label: 'شبکه و عبور از VPN', palette: p),
                GlassCard(
                  palette: p,
                  padding: EdgeInsets.zero,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 14, 16, 10),
                        child: Row(
                          children: [
                            Container(
                              width: 36,
                              height: 36,
                              decoration: BoxDecoration(
                                color: c.vpnStatus.viaVpn ? p.accentBg : p.successBg,
                                borderRadius: BorderRadius.circular(11),
                              ),
                              child: Icon(
                                c.vpnStatus.viaVpn ? Icons.vpn_lock_rounded : Icons.wifi_rounded,
                                size: 19,
                                color: c.vpnStatus.viaVpn ? p.accent : p.success,
                              ),
                            ),
                            const SizedBox(width: 11),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    c.vpnStatus.viaVpn
                                        ? 'VPN روی گوشی روشن است'
                                        : 'اتصال مستقیم بدون VPN',
                                    style: TextStyle(
                                      color: p.textPrimary,
                                      fontSize: 13.5,
                                      fontWeight: FontWeight.w800,
                                    ),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    c.vpnStatus.transport.isNotEmpty
                                        ? 'شبکه فعلی: ${c.vpnStatus.transport}'
                                        : 'وضعیت شبکه آنلاین',
                                    style: TextStyle(color: p.textMuted, fontSize: 11.5),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                      Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),
                      _GroupedSwitchRow(
                        palette: p,
                        label: 'بایپس خودکار VPN برای کلاس‌ها و وادانا',
                        value: s.bypassVpnForClasses,
                        onChanged: (v) {
                          c.updateAppearance(bypassVpnForClasses: v);
                          showActionToast(
                            context,
                            p,
                            v
                                ? 'بایپس خودکار VPN فعال و ذخیره شد'
                                : 'بایپس خودکار VPN غیرفعال شد',
                            isSuccess: v,
                          );
                        },
                      ),
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'هنگام روشن بودن فیلترشکن، اتصال وادانا و کلاس ادوبی کانکت را بدون قطعی VPN از شبکه مستقیم گوشی عبور می‌دهد.',
                              style: TextStyle(
                                color: p.textMuted,
                                fontSize: 11.5,
                                height: 1.5,
                              ),
                            ),
                            const SizedBox(height: 12),
                            Row(
                              children: [
                                Expanded(
                                  child: GlassPillButton(
                                    palette: p,
                                    height: 38,
                                    radius: 11,
                                    icon: Icons.network_check_rounded,
                                    label: c.bypassProbeBusy
                                        ? 'در حال تست...'
                                        : 'تست عبور از VPN',
                                    active: true,
                                    onPressed:
                                        c.bypassProbeBusy ? null : c.probeDirectVpnBypass,
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: GlassPillButton(
                                    palette: p,
                                    height: 38,
                                    radius: 11,
                                    icon: Icons.vpn_key_outlined,
                                    label: 'تنظیمات VPN',
                                    onPressed: c.openAndroidVpnSettings,
                                  ),
                                ),
                              ],
                            ),
                            if (c.bypassProbeDetail.isNotEmpty) ...[
                              const SizedBox(height: 10),
                              Container(
                                width: double.infinity,
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 11, vertical: 8),
                                decoration: BoxDecoration(
                                  color: c.bypassProbeOk == true ? p.successBg : p.warnBg,
                                  borderRadius: BorderRadius.circular(10),
                                  border: Border.all(
                                    color: c.bypassProbeOk == true
                                        ? p.successBorder
                                        : p.warnBorder,
                                  ),
                                ),
                                child: Text(
                                  c.bypassProbeDetail,
                                  style: TextStyle(
                                    color: c.bypassProbeOk == true ? p.success : p.warn,
                                    fontSize: 11.5,
                                    fontWeight: FontWeight.w700,
                                    height: 1.45,
                                  ),
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                if (cat == 'all') const SizedBox(height: 22),
              ],

              // ---------------------------------------------------------------
              // CATEGORY 4: CLASS LIVE VOICE & SHARED MEDIA
              // ---------------------------------------------------------------
              if (showMedia) ...[
                _SectionHeading(label: 'صدای زنده و اسلایدهای کلاس', palette: p),
                GlassCard(
                  palette: p,
                  padding: EdgeInsets.zero,
                  child: Column(
                    children: [
                      _GroupedSwitchRow(
                        palette: p,
                        label: 'صدای زنده کلاس (VoIP)',
                        value: s.voiceEnabled,
                        onChanged: (v) {
                          c.setClassVoiceEnabled(v);
                          showActionToast(
                            context,
                            p,
                            v ? 'صدای زنده کلاس روشن شد' : 'صدای زنده کلاس بی‌صدا شد',
                            isSuccess: v,
                          );
                        },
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
                        onChanged: (v) {
                          c.setClassVoiceActiveOnly(v);
                          showActionToast(
                            context,
                            p,
                            v
                                ? 'پخش صدا فقط برای اکانت فعال تنظیم شد'
                                : 'پخش صدا برای همه اکانت‌ها فعال شد',
                            isSuccess: v,
                          );
                        },
                      ),
                      Divider(height: 1, indent: 16, endIndent: 16, color: p.hairline),
                      _GroupedSwitchRow(
                        palette: p,
                        label: 'دریافت اشتراک صفحه زنده استاد',
                        value: s.receiveScreenShare,
                        onChanged: (v) {
                          c.setReceiveScreenShare(v);
                          showActionToast(
                            context,
                            p,
                            v
                                ? 'دریافت اشتراک صفحه زنده استاد فعال شد'
                                : 'دریافت اشتراک صفحه زنده استاد غیرفعال شد',
                            isSuccess: v,
                          );
                        },
                      ),
                    ],
                  ),
                ),
                if (cat == 'all') const SizedBox(height: 22),
              ],

              // ---------------------------------------------------------------
              // CATEGORY 5: GEMINI LIVE ASSISTANT
              // ---------------------------------------------------------------
              if (showGemini) ...[
                _SectionHeading(label: 'دستیار Gemini Live', palette: p),
                GlassCard(
                  palette: p,
                  padding: EdgeInsets.zero,
                  child: Column(
                    children: [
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
                      if (_showApiKeyEditor || (!hasApiKey && cat == 'gemini')) ...[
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
                                      onPressed: () =>
                                          setState(() => _obscureKey = !_obscureKey),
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
                                  await c.updateGeminiSettings(
                                    apiKey: _apiKeyCtrl.text,
                                    proxyUrl: _proxyCtrl.text,
                                  );
                                  if (!context.mounted) return;
                                  setState(() => _showApiKeyEditor = false);
                                  showActionToast(
                                    context,
                                    p,
                                    'کلید API به‌صورت امن روی گوشی ذخیره شد',
                                  );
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
                        onChanged: (v) {
                          c.updateGeminiSettings(requireVpn: v);
                          showActionToast(
                            context,
                            p,
                            v
                                ? 'الزام عبور از VPN برای جمنای فعال شد'
                                : 'الزام عبور از VPN برای جمنای غیرفعال شد',
                            isSuccess: v,
                          );
                        },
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
                                  'پراکسی محلی (اختیاری)',
                                  style: TextStyle(
                                    color: p.textPrimary,
                                    fontSize: 13.5,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              Text(
                                _proxyCtrl.text.trim().isNotEmpty
                                    ? _proxyCtrl.text.trim()
                                    : 'تنظیم نشده',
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
              ],

              const SizedBox(height: 20),

              Center(
                child: Text(
                  '$appNameFa • نسخه اندروید ${toPersianDigits(appVersion)}',
                  style: TextStyle(color: p.textMuted, fontSize: 11.5),
                ),
              ),
              const SizedBox(height: 4),
              DeveloperSiteFooter(
                palette: p,
                onTap: () => c.platform.openUrl(developerSiteUrl),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildPermissionsBanner(
    AppController c,
    AppPalette p,
    bool allPermsOk,
    bool permsExpanded,
  ) {
    final perm = c.permissions;
    return Container(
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
                    allPermsOk ? Icons.verified_user_rounded : Icons.shield_outlined,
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
                      Icon(Icons.rocket_launch_outlined, size: 18, color: p.textSecondary),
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
