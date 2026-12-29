import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 7: Gemini Live Voice & Text Assistant — Obsidian Calm & Solar Gold redesign.
/// Features borderless minimal top header, open-canvas solar-gold acoustic waveform hero,
/// editorial 2px gold-accent AI responses, clean non-truncated quick chips, and floating
/// composer with a prominent circular solar-gold Voice Call / Send CTA.
class GeminiLiveScreen extends StatefulWidget {
  const GeminiLiveScreen({
    super.key,
    required this.controller,
    required this.palette,
    this.compactSheet = false,
  });

  final AppController controller;
  final AppPalette palette;
  final bool compactSheet;

  @override
  State<GeminiLiveScreen> createState() => _GeminiLiveScreenState();
}

class _GeminiLiveScreenState extends State<GeminiLiveScreen> {
  final TextEditingController _inputCtrl = TextEditingController();
  final ScrollController _scrollCtrl = ScrollController();

  @override
  void dispose() {
    _inputCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  void _send() {
    final t = _inputCtrl.text.trim();
    if (t.isEmpty) return;
    HapticFeedback.lightImpact();
    widget.controller.sendGeminiText(t);
    _inputCtrl.clear();
    setState(() {});
    Future<void>.delayed(const Duration(milliseconds: 100), () {
      if (_scrollCtrl.hasClients) {
        _scrollCtrl.animateTo(
          _scrollCtrl.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = widget.palette;
    final connected = c.geminiState == 'connected';
    final connecting = c.geminiState == 'connecting';
    final hasProxy = c.settings.geminiProxyUrl.trim().isNotEmpty;
    final vpnOk = c.vpnStatus.viaVpn || hasProxy;
    final hasText = _inputCtrl.text.trim().isNotEmpty;
    final hasFeed = c.geminiFeed.isNotEmpty;

    final statusSummary =
        '${connected ? 'متصل' : c.geminiStatusText} • ${c.settings.geminiThinkingLevel} • ${vpnOk ? (hasProxy ? 'پراکسی' : 'VPN') : 'بدون VPN'}';

    final waveCaption = connecting
        ? 'در حال اتصال به Gemini Live...'
        : (connected
            ? (c.micMuted ? 'میکروفون بسته است' : 'در حال گوش دادن...')
            : 'آماده گفتگوی صوتی و متنی');

    return Column(
      children: [
        // 1. Borderless Minimal Top Header
        Padding(
          padding: EdgeInsets.fromLTRB(16, widget.compactSheet ? 4 : 10, 16, 8),
          child: Row(
            children: [
              if (!widget.compactSheet) ...[
                BrandLogoBadge(palette: p, size: 30),
                const SizedBox(width: 8),
              ],
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Flexible(
                          child: Text(
                            'جمنای زنده',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: p.textPrimary,
                              fontSize: 15.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                        const SizedBox(width: 4),
                        Icon(Icons.auto_awesome_rounded, color: p.accent, size: 15),
                      ],
                    ),
                    const SizedBox(height: 2),
                    Row(
                      children: [
                        Container(
                          width: 6.5,
                          height: 6.5,
                          decoration: BoxDecoration(
                            color: connected
                                ? p.success
                                : (connecting ? p.warn : (vpnOk ? p.textMuted : p.danger)),
                            shape: BoxShape.circle,
                          ),
                        ),
                        const SizedBox(width: 5),
                        Expanded(
                          child: Text(
                            statusSummary,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: p.textSecondary,
                              fontSize: 11,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 6),
              if (!widget.compactSheet) ...[
                Material(
                  key: const Key('gemini_key_model_btn'),
                  color: c.geminiApiKey.trim().isEmpty ? p.accentBg : p.cardBg,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(999),
                    side: BorderSide(
                      color: c.geminiApiKey.trim().isEmpty ? p.accentBorder : p.cardBorder,
                      width: 0.9,
                    ),
                  ),
                  child: InkWell(
                    borderRadius: BorderRadius.circular(999),
                    onTap: () {
                      HapticFeedback.selectionClick();
                      c.openSettingsCategory('gemini');
                    },
                    child: Container(
                      height: 31,
                      padding: const EdgeInsets.symmetric(horizontal: 9),
                      alignment: Alignment.center,
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(
                            Icons.key_rounded,
                            size: 13.5,
                            color: c.geminiApiKey.trim().isEmpty ? p.accent : p.textSecondary,
                          ),
                          const SizedBox(width: 4),
                          Text(
                            (!c.hasAnyVadanaLogin && hasFeed) ? 'کلید' : 'کلید و مدل',
                            style: TextStyle(
                              color: c.geminiApiKey.trim().isEmpty
                                  ? p.accentSoft
                                  : p.textPrimary,
                              fontSize: 11,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 3),
              ],
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: c.speakerMuted ? Icons.volume_off_rounded : Icons.volume_up_rounded,
                tooltip: c.speakerMuted ? 'وصل کردن بلندگو' : 'بی‌صدا کردن بلندگو',
                size: 32,
                danger: c.speakerMuted,
                onTap: c.toggleSpeakerMute,
              ),
              if (hasFeed)
                FrostedIconButton(
                  palette: p,
                  bare: true,
                  icon: Icons.delete_outline_rounded,
                  tooltip: 'پاک کردن گفتگو',
                  size: 32,
                  onTap: c.clearGeminiFeed,
                ),
              if (!widget.compactSheet && !c.hasAnyVadanaLogin) ...[
                const SizedBox(width: 4),
                VadanaLoginButton(controller: c, palette: p),
              ],
            ],
          ),
        ),

        // 2. Serene Open-Canvas Solar-Gold Acoustic Waveform Hero
        Padding(
          padding: EdgeInsets.symmetric(
            horizontal: 32,
            vertical: widget.compactSheet ? 6 : (hasFeed ? 12 : 24),
          ),
          child: Column(
            children: [
              GestureDetector(
                onTap: () {
                  HapticFeedback.lightImpact();
                  if (connected) {
                    c.toggleMicMute();
                  } else if (!connecting) {
                    c.connectGeminiLive();
                  }
                },
                child: SizedBox(
                  width: 196,
                  height: widget.compactSheet ? 44 : (hasFeed ? 62 : 84),
                  child: CustomPaint(
                    painter: _MinimalWaveformPainter(
                      level: connected && !c.micMuted ? c.audioLevel : 0.0,
                      accent: p.accent,
                      muted: p.accent.withValues(alpha: connected ? 0.35 : 0.55),
                      active: connected && !c.micMuted,
                    ),
                  ),
                ),
              ),
              const SizedBox(height: 10),
              Text(
                waveCaption,
                style: TextStyle(
                  color: p.textSecondary,
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                ),
              ),
              if (connected) ...[
                const SizedBox(height: 8),
                GestureDetector(
                  onTap: () {
                    HapticFeedback.lightImpact();
                    c.disconnectGeminiLive();
                  },
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
                    decoration: BoxDecoration(
                      color: p.dangerBg,
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(color: p.dangerBorder, width: 0.85),
                    ),
                    child: Text(
                      'پایان گفتگوی صوتی',
                      style: TextStyle(
                        color: p.danger,
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),

        // 3. Editorial Transcript Stream
        Expanded(
          child: !hasFeed
              ? Center(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 12),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(
                          'دستیار هوشمند درسی و آزمون',
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 15,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          'متصل به اسلایدهای کلاس، سؤالات آزمون و وضعیت کلاس‌های شما • سطح تفکر فعلی: ${c.settings.geminiThinkingLevel}',
                          textAlign: TextAlign.center,
                          style: TextStyle(
                            color: p.textMuted,
                            fontSize: 12.5,
                            height: 1.6,
                          ),
                        ),
                        if (!widget.compactSheet && c.geminiApiKey.trim().isEmpty) ...[
                          const SizedBox(height: 14),
                          GlassPillButton(
                            palette: p,
                            height: 38,
                            active: true,
                            icon: Icons.key_rounded,
                            label: 'تنظیم کلید API جمنای',
                            onPressed: () => c.openSettingsCategory('gemini'),
                          ),
                        ],
                      ],
                    ),
                  ),
                )
              : ListView.builder(
                  controller: _scrollCtrl,
                  padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
                  itemCount: c.geminiFeed.length,
                  itemBuilder: (ctx, i) => _GeminiEditorialEntry(
                    key: ValueKey(c.geminiFeed[i].id),
                    entry: c.geminiFeed[i],
                    palette: p,
                  ),
                ),
        ),

        // 4. Clean Non-Truncated Quick Action Chips
        SizedBox(
          height: 36,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            children: [
              _QuickActionChip(
                palette: p,
                icon: Icons.photo_library_outlined,
                label: 'تحلیل اسلاید',
                onTap: () {
                  final activeSlide = c.activeRuntime.activeSharedItem;
                  if (activeSlide != null) {
                    c.askGeminiAboutSharedImage(activeSlide);
                  } else {
                    c.sendGeminiText('آخرین اسلاید یا تصویر به‌اشتراک‌گذاشته‌شده کلاس را خلاصه کن.');
                  }
                },
              ),
              const SizedBox(width: 8),
              _QuickActionChip(
                palette: p,
                icon: Icons.edit_note_rounded,
                label: 'سؤال آزمون',
                highlighted: c.examController.attemptActive,
                onTap: c.sendCurrentExamQuestionToGemini,
              ),
              const SizedBox(width: 8),
              _QuickActionChip(
                palette: p,
                icon: Icons.description_outlined,
                label: 'گزارش کلاس',
                onTap: () => c.sendGeminiText(
                  'یک گزارش کوتاه از پیشرفت درسی، حضور در کلاس‌ها و آزمون‌های تکمیل‌شده من ارائه بده.',
                ),
              ),
            ],
          ),
        ),

        // 5. Floating Bottom Composer + Prominent Circular Solar-Gold Voice/Send CTA
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          child: Row(
            children: [
              Expanded(
                child: Container(
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder, width: 0.85),
                  ),
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  child: TextField(
                    controller: _inputCtrl,
                    minLines: 1,
                    maxLines: 3,
                    textInputAction: TextInputAction.send,
                    onChanged: (_) => setState(() {}),
                    onSubmitted: (_) => _send(),
                    decoration: const InputDecoration(
                      hintText: 'پیام یا دستور به جمنای...',
                      filled: false,
                      border: InputBorder.none,
                      enabledBorder: InputBorder.none,
                      focusedBorder: InputBorder.none,
                      contentPadding: EdgeInsets.symmetric(vertical: 12),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              // Prominent Circular Solar-Gold Action Button (Send when typing, Mic/Connect otherwise)
              Tooltip(
                message: hasText
                    ? 'ارسال پیام متنی'
                    : (connected
                        ? (c.micMuted ? 'باز کردن میکروفون' : 'بستن میکروفون')
                        : 'شروع گفتگوی صوتی زنده'),
                child: Container(
                  width: 48,
                  height: 48,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: (connected && c.micMuted && !hasText) ? p.danger : p.accent,
                    boxShadow: [
                      BoxShadow(
                        color: p.accentGlow,
                        blurRadius: 12,
                        offset: const Offset(0, 2),
                      ),
                    ],
                  ),
                  child: Material(
                    color: Colors.transparent,
                    child: InkWell(
                      customBorder: const CircleBorder(),
                      onTap: () {
                        HapticFeedback.lightImpact();
                        if (hasText) {
                          if (!connected && !connecting) {
                            c.connectGeminiLive();
                          }
                          _send();
                        } else if (connected) {
                          c.toggleMicMute();
                        } else if (!connecting) {
                          c.connectGeminiLive();
                        }
                      },
                      child: connecting && !hasText
                          ? Center(
                              child: SizedBox(
                                width: 20,
                                height: 20,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2.2,
                                  color: p.onAccent,
                                ),
                              ),
                            )
                          : Icon(
                              hasText
                                  ? Icons.send_rounded
                                  : (connected && c.micMuted
                                      ? Icons.mic_off_rounded
                                      : Icons.mic_rounded),
                              color: (connected && c.micMuted && !hasText)
                                  ? Colors.white
                                  : p.onAccent,
                              size: 22,
                            ),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _QuickActionChip extends StatelessWidget {
  const _QuickActionChip({
    required this.palette,
    required this.icon,
    required this.label,
    required this.onTap,
    this.highlighted = false,
  });

  final AppPalette palette;
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  final bool highlighted;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: highlighted ? palette.accentBg : palette.cardBg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(999),
        side: BorderSide(
          color: highlighted ? palette.accentBorder : palette.cardBorder,
          width: 0.85,
        ),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(999),
        onTap: () {
          HapticFeedback.selectionClick();
          onTap();
        },
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 13),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                icon,
                size: 15,
                color: highlighted ? palette.accent : palette.textSecondary,
              ),
              const SizedBox(width: 6),
              Text(
                label,
                style: TextStyle(
                  color: highlighted ? palette.accentSoft : palette.textPrimary,
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _GeminiEditorialEntry extends StatelessWidget {
  const _GeminiEditorialEntry({
    super.key,
    required this.entry,
    required this.palette,
  });

  final GeminiFeedEntry entry;
  final AppPalette palette;

  @override
  Widget build(BuildContext context) {
    final shortTime = entry.timeStr.length >= 5 ? entry.timeStr.substring(0, 5) : entry.timeStr;

    if (entry.role == 'tool' || entry.role == 'system' || entry.role == 'error') {
      final isErr = entry.role == 'error';
      final isTool = entry.role == 'tool';
      return Center(
        child: Container(
          margin: const EdgeInsets.symmetric(vertical: 6),
          padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 7),
          decoration: BoxDecoration(
            color: isErr ? palette.dangerBg : palette.cardBg,
            borderRadius: BorderRadius.circular(999),
            border: Border.all(
              color: isErr ? palette.dangerBorder : palette.cardBorder,
            ),
          ),
          child: Text(
            entry.text,
            textAlign: TextAlign.center,
            style: TextStyle(
              color: isErr
                  ? palette.danger
                  : (isTool ? palette.accentSoft : palette.textSecondary),
              fontSize: 11.5,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      );
    }

    // User Message: Borderless #161921 rounded bubble aligned to start (right in RTL)
    if (entry.role == 'user') {
      return Align(
        alignment: AlignmentDirectional.centerStart,
        child: Container(
          margin: const EdgeInsets.symmetric(vertical: 6),
          constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.80),
          padding: const EdgeInsets.fromLTRB(14, 11, 14, 9),
          decoration: BoxDecoration(
            color: palette.bubbleIncoming,
            borderRadius: const BorderRadiusDirectional.only(
              topStart: Radius.circular(18),
              topEnd: Radius.circular(18),
              bottomStart: Radius.circular(6),
              bottomEnd: Radius.circular(18),
            ),
            border: Border.all(color: palette.cardBorder, width: 0.85),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SelectableText(
                entry.text,
                style: TextStyle(
                  color: palette.textPrimary,
                  fontSize: 14,
                  height: 1.55,
                ),
              ),
              const SizedBox(height: 5),
              Text(
                toPersianDigits(shortTime),
                style: TextStyle(color: palette.textMuted, fontSize: 10.5),
              ),
            ],
          ),
        ),
      );
    }

    // Gemini AI Response: Editorial text directly on obsidian with 2px solar-gold vertical accent bar
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 10),
      child: IntrinsicHeight(
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Container(
              width: 2.2,
              decoration: BoxDecoration(
                color: palette.accent,
                borderRadius: BorderRadius.circular(999),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(top: 3),
                        child: Icon(Icons.auto_awesome_rounded, color: palette.accent, size: 15),
                      ),
                      const SizedBox(width: 7),
                      Expanded(
                        child: SelectableText(
                          entry.text,
                          style: TextStyle(
                            color: palette.textPrimary,
                            fontSize: 14.5,
                            fontWeight: FontWeight.w500,
                            height: 1.65,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    toPersianDigits(shortTime),
                    style: TextStyle(color: palette.textMuted, fontSize: 10.5),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _MinimalWaveformPainter extends CustomPainter {
  const _MinimalWaveformPainter({
    required this.level,
    required this.accent,
    required this.muted,
    required this.active,
  });

  final double level;
  final Color accent;
  final Color muted;
  final bool active;

  @override
  void paint(Canvas canvas, Size size) {
    const barCount = 19;
    const barW = 4.0;
    final gap = (size.width - barCount * barW) / (barCount - 1);
    final midY = size.height / 2;
    final paint = Paint()
      ..color = active ? accent : muted
      ..style = PaintingStyle.fill;

    for (var i = 0; i < barCount; i++) {
      final norm = (i - (barCount - 1) / 2).abs() / ((barCount - 1) / 2);
      final envelope = math.cos(norm * math.pi / 2).clamp(0.14, 1.0);
      final dynamicWave = active
          ? (0.28 + (level.clamp(0.15, 1.0) * 0.72 * envelope * (0.62 + 0.38 * math.sin(i * 1.4 + level * 12))))
          : (0.16 + 0.56 * envelope * (0.55 + 0.45 * math.cos(i * 1.15)));
      final h = (size.height * dynamicWave).clamp(6.0, size.height);
      final x = i * (barW + gap);
      canvas.drawRRect(
        RRect.fromRectAndRadius(
          Rect.fromLTWH(x, midY - h / 2, barW, h),
          const Radius.circular(999),
        ),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _MinimalWaveformPainter old) =>
      old.level != level || old.active != active || old.accent != accent;
}
