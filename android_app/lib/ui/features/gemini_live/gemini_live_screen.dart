import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Screen 6: Gemini Live Voice & Text Assistant (also used inside the Exam Mini-Sheet)
/// Redesigned to exact Nano Banana aesthetic: unified voice console, golden waveform,
/// crisp control pills, and golden-bordered sparkle response bubbles.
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

    return Column(
      children: [
        // 1. Unified Sleek Voice Console Card (exact match to Nano Banana Screen 6)
        Padding(
          padding: EdgeInsets.fromLTRB(16, widget.compactSheet ? 4 : 10, 16, 10),
          child: GlassCard(
            palette: p,
            glow: connected,
            radius: 22,
            padding: const EdgeInsets.all(14),
            child: Column(
              children: [
                // Header Row
                Row(
                  children: [
                    if (!widget.compactSheet) ...[
                      BrandLogoBadge(palette: p, size: 34),
                      const SizedBox(width: 9),
                    ],
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Flexible(
                                child: Text(
                                  'Gemini Live',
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
                              Icon(Icons.auto_awesome_rounded, color: p.accent, size: 16),
                            ],
                          ),
                          Text(
                            connected ? 'متصل — در حال گوش دادن' : c.geminiStatusText,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: connected ? p.success : p.textMuted,
                              fontSize: 11,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 6),
                    StatusPill(
                      label: vpnOk ? (hasProxy ? 'پراکسی' : 'VPN فعال') : 'بدون VPN',
                      color: vpnOk ? p.accentSoft : p.danger,
                      bgColor: vpnOk ? p.accentBg : p.dangerBg,
                      showDot: true,
                      compact: true,
                    ),
                  ],
                ),

                const SizedBox(height: 12),

                // Golden Waveform + Thinking Badge
                Row(
                  children: [
                    Expanded(
                      child: SizedBox(
                        height: widget.compactSheet ? 38 : 48,
                        child: CustomPaint(
                          painter: _GoldenWaveformPainter(
                            level: connected ? c.audioLevel : 0.0,
                            accent: p.accent,
                            muted: p.textMuted.withValues(alpha: 0.35),
                            active: connected,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 10),
                    StatusPill(
                      label: 'تفکر: ${c.settings.geminiThinkingLevel}',
                      color: p.textSecondary,
                      bgColor: p.inputBg,
                      borderColor: p.cardBorder,
                      compact: true,
                    ),
                  ],
                ),

                const SizedBox(height: 12),

                // Compact Action Strip 1: Primary Call + Smart Tools
                SizedBox(
                  height: 36,
                  child: ListView(
                    scrollDirection: Axis.horizontal,
                    children: [
                      if (connected)
                        GlassPillButton(
                          palette: p,
                          height: 36,
                          color: p.danger,
                          bgColor: p.dangerBg,
                          borderColor: p.dangerBorder,
                          icon: Icons.power_settings_new_rounded,
                          label: 'پایان گفتگو',
                          onPressed: c.disconnectGeminiLive,
                        )
                      else
                        PrimaryGlowButton(
                          palette: p,
                          fullWidth: false,
                          height: 36,
                          radius: 999,
                          icon: Icons.graphic_eq_rounded,
                          label: connecting ? 'در حال اتصال...' : 'شروع گفتگو',
                          loading: connecting,
                          onPressed: c.connectGeminiLive,
                        ),
                      const SizedBox(width: 7),
                      GlassPillButton(
                        palette: p,
                        height: 36,
                        active: c.examController.attemptActive,
                        icon: Icons.edit_note_rounded,
                        label: 'سؤال آزمون',
                        onPressed: c.sendCurrentExamQuestionToGemini,
                      ),
                      const SizedBox(width: 7),
                      GlassPillButton(
                        palette: p,
                        height: 36,
                        icon: Icons.insights_rounded,
                        label: 'گزارش آزمون‌ها',
                        onPressed: () => c.sendGeminiText(
                          'یک گزارش کوتاه از پیشرفت درسی، حضور در کلاس‌ها و آزمون‌های تکمیل‌شده من ارائه بده.',
                        ),
                      ),
                      if (!widget.compactSheet) ...[
                        const SizedBox(width: 7),
                        GlassPillButton(
                          palette: p,
                          height: 36,
                          icon: Icons.settings_outlined,
                          label: 'تنظیم API',
                          onPressed: () => c.selectTab(6),
                        ),
                      ],
                    ],
                  ),
                ),

                const SizedBox(height: 8),

                // Compact Action Strip 2: Mic / Speaker / Clear
                Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Flexible(
                      child: GlassPillButton(
                        palette: p,
                        height: 34,
                        active: connected && !c.micMuted,
                        color: c.micMuted ? p.danger : null,
                        bgColor: c.micMuted ? p.dangerBg : null,
                        borderColor: c.micMuted ? p.dangerBorder : null,
                        icon: c.micMuted ? Icons.mic_off_rounded : Icons.mic_rounded,
                        label: c.micMuted ? 'میکروفون بسته' : 'میکروفون باز',
                        onPressed: c.toggleMicMute,
                      ),
                    ),
                    const SizedBox(width: 7),
                    Flexible(
                      child: GlassPillButton(
                        palette: p,
                        height: 34,
                        color: c.speakerMuted ? p.danger : null,
                        bgColor: c.speakerMuted ? p.dangerBg : null,
                        icon: c.speakerMuted ? Icons.volume_off_rounded : Icons.volume_up_rounded,
                        label: c.speakerMuted ? 'بلندگو بسته' : 'بلندگو باز',
                        onPressed: c.toggleSpeakerMute,
                      ),
                    ),
                    if (c.geminiFeed.isNotEmpty) ...[
                      const SizedBox(width: 7),
                      GlassPillButton(
                        palette: p,
                        height: 34,
                        icon: Icons.delete_outline_rounded,
                        label: 'پاک کردن',
                        onPressed: c.clearGeminiFeed,
                      ),
                    ],
                  ],
                ),
              ],
            ),
          ),
        ),

        // 2. Clean Conversation Stream
        Expanded(
          child: c.geminiFeed.isEmpty
              ? Center(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.all(26),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Container(
                          width: 60,
                          height: 60,
                          decoration: BoxDecoration(
                            color: p.accentBg,
                            shape: BoxShape.circle,
                            border: Border.all(color: p.accentBorder),
                          ),
                          child: Icon(Icons.auto_awesome_rounded, color: p.accent, size: 30),
                        ),
                        const SizedBox(height: 12),
                        Text(
                          'آماده گفتگوی صوتی و متنی زنده',
                          style: TextStyle(color: p.textPrimary, fontSize: 15, fontWeight: FontWeight.w800),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          'متصل به تمام بخش‌های «ما که حاضریم» با سطح تفکر HIGH و استخراج مستقیم متنی سؤالات آزمون.',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: p.textSecondary, fontSize: 12.5, height: 1.55),
                        ),
                      ],
                    ),
                  ),
                )
              : ListView.builder(
                  controller: _scrollCtrl,
                  padding: const EdgeInsets.fromLTRB(16, 2, 16, 12),
                  itemCount: c.geminiFeed.length,
                  itemBuilder: (ctx, i) => _GeminiBubble(
                    key: ValueKey(c.geminiFeed[i].id),
                    entry: c.geminiFeed[i],
                    palette: p,
                  ),
                ),
        ),

        // 3. Sleek Pill Composer (works simultaneously during voice call)
        Container(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 10),
          decoration: BoxDecoration(
            border: Border(top: BorderSide(color: p.hairline)),
          ),
          child: Row(
            children: [
              Expanded(
                child: Container(
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder),
                  ),
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  child: TextField(
                    controller: _inputCtrl,
                    minLines: 1,
                    maxLines: 3,
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _send(),
                    decoration: InputDecoration(
                      hintText: connected
                          ? 'پیام متنی حین گفتگوی صوتی...'
                          : 'ابتدا روی «شروع گفتگو» بزنید...',
                      filled: false,
                      border: InputBorder.none,
                      enabledBorder: InputBorder.none,
                      focusedBorder: InputBorder.none,
                      contentPadding: const EdgeInsets.symmetric(vertical: 11),
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Opacity(
                opacity: connected ? 1.0 : 0.45,
                child: Container(
                  width: 46,
                  height: 46,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: LinearGradient(colors: [p.accent, p.accentDeep]),
                  ),
                  child: Material(
                    color: Colors.transparent,
                    child: InkWell(
                      customBorder: const CircleBorder(),
                      onTap: connected ? _send : null,
                      child: Icon(Icons.send_rounded, color: p.onAccent, size: 20),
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

class _GeminiBubble extends StatelessWidget {
  const _GeminiBubble({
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
      return Container(
        width: double.infinity,
        margin: const EdgeInsets.symmetric(vertical: 5),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 9),
        decoration: BoxDecoration(
          color: isErr ? palette.dangerBg : (isTool ? palette.accentBg : palette.cardSubtle),
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: isErr
                ? palette.dangerBorder
                : (isTool ? palette.accentBorder : palette.cardBorder),
          ),
        ),
        child: Text(
          entry.text,
          textAlign: TextAlign.center,
          style: TextStyle(
            color: isErr ? palette.danger : (isTool ? palette.accentSoft : palette.textSecondary),
            fontSize: 12,
            fontWeight: FontWeight.w700,
            height: 1.45,
          ),
        ),
      );
    }

    final isUser = entry.role == 'user';
    return Align(
      alignment: isUser ? AlignmentDirectional.centerStart : AlignmentDirectional.centerEnd,
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Container(
            margin: const EdgeInsets.symmetric(vertical: 6),
            constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.84),
            padding: const EdgeInsets.fromLTRB(14, 11, 14, 9),
            decoration: BoxDecoration(
              color: isUser ? palette.cardBg : palette.accentBg,
              borderRadius: BorderRadiusDirectional.only(
                topStart: const Radius.circular(18),
                topEnd: const Radius.circular(18),
                bottomStart: Radius.circular(isUser ? 6 : 18),
                bottomEnd: Radius.circular(isUser ? 18 : 6),
              ),
              border: Border.all(
                color: isUser ? palette.cardBorder : palette.accentBorder,
                width: isUser ? 1 : 1.2,
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SelectableText(
                  entry.text,
                  style: TextStyle(
                    color: palette.textPrimary,
                    fontSize: 14,
                    fontWeight: isUser ? FontWeight.w500 : FontWeight.w600,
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
          if (!isUser)
            PositionedDirectional(
              top: 0,
              start: -6,
              child: Icon(Icons.auto_awesome_rounded, color: palette.accent, size: 17),
            ),
        ],
      ),
    );
  }
}

class _GoldenWaveformPainter extends CustomPainter {
  const _GoldenWaveformPainter({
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
    const barCount = 31;
    const barW = 3.5;
    final gap = (size.width - barCount * barW) / (barCount - 1);
    final midY = size.height / 2;
    final paint = Paint()
      ..color = active ? accent : muted
      ..style = PaintingStyle.fill;

    for (var i = 0; i < barCount; i++) {
      final norm = (i - barCount / 2).abs() / (barCount / 2);
      final envelope = math.cos(norm * math.pi / 2).clamp(0.18, 1.0);
      final baseWave = active
          ? (0.24 + (level * 0.76 * envelope * (0.6 + 0.4 * math.sin(i * 1.5 + level * 14))))
          : (0.18 + 0.22 * envelope * (0.5 + 0.5 * math.cos(i * 0.9)));
      final h = (size.height * baseWave).clamp(5.0, size.height);
      final x = i * (barW + gap);
      canvas.drawRRect(
        RRect.fromRectAndRadius(Rect.fromLTWH(x, midY - h / 2, barW, h), const Radius.circular(3)),
        paint,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _GoldenWaveformPainter old) =>
      old.level != level || old.active != active || old.accent != accent;
}
