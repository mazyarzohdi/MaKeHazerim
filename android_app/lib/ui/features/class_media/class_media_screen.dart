import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

/// Opens a minimalist bottom sheet for controlling Live Class VoIP Audio
/// (mute/unmute, 0-150% volume, active-account isolation, live speakers roster).
void showClassVoiceControlSheet(
  BuildContext context, {
  required AppController controller,
  required AppPalette palette,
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
      builder: (ctx, _) {
        final s = controller.settings;
        final rt = controller.activeRuntime;
        final speakers = rt.voiceSpeakers;

        return SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Center(
                  child: Container(
                    width: 38,
                    height: 4,
                    decoration: BoxDecoration(
                      color: palette.textMuted.withValues(alpha: 0.35),
                      borderRadius: BorderRadius.circular(999),
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                Row(
                  children: [
                    Container(
                      width: 40,
                      height: 40,
                      decoration: BoxDecoration(
                        color: s.voiceEnabled ? palette.accentBg : palette.cardBg,
                        shape: BoxShape.circle,
                      ),
                      child: Icon(
                        s.voiceEnabled ? Icons.graphic_eq_rounded : Icons.volume_off_rounded,
                        color: s.voiceEnabled ? palette.accent : palette.textMuted,
                        size: 20,
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'صدای زنده کلاس (VoIP)',
                            style: TextStyle(
                              color: palette.textPrimary,
                              fontSize: 15,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            s.voiceEnabled
                                ? 'پخش زنده برای «${rt.config.label}» فعال است'
                                : 'صدای کلاس بی‌صدا شده است',
                            style: TextStyle(color: palette.textMuted, fontSize: 12),
                          ),
                        ],
                      ),
                    ),
                    MinimalSwitch(
                      palette: palette,
                      value: s.voiceEnabled,
                      onChanged: controller.setClassVoiceEnabled,
                    ),
                  ],
                ),
                const SizedBox(height: 16),

                // Volume Slider + Active Account Toggle (Grouped Tonal Card)
                GlassCard(
                  palette: palette,
                  radius: 16,
                  padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Text(
                            'بلندی صدا',
                            style: TextStyle(
                              color: palette.textSecondary,
                              fontSize: 12.5,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const Spacer(),
                          Text(
                            '${toPersianDigits((s.voiceVolume * 100).round())}٪',
                            style: TextStyle(
                              color: palette.accent,
                              fontSize: 13,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ],
                      ),
                      Slider(
                        value: s.voiceVolume.clamp(0.0, 1.5),
                        min: 0.0,
                        max: 1.5,
                        divisions: 15,
                        onChanged: s.voiceEnabled ? controller.setClassVoiceVolume : null,
                      ),
                      Row(
                        children: [
                          for (final preset in const [0.5, 1.0, 1.3]) ...[
                            Expanded(
                              child: Padding(
                                padding: const EdgeInsets.symmetric(horizontal: 3),
                                child: GlassPillButton(
                                  palette: palette,
                                  height: 32,
                                  radius: 10,
                                  active: (s.voiceVolume - preset).abs() < 0.04,
                                  label: '${toPersianDigits((preset * 100).round())}٪',
                                  onPressed: s.voiceEnabled
                                      ? () => controller.setClassVoiceVolume(preset)
                                      : null,
                                ),
                              ),
                            ),
                          ],
                        ],
                      ),
                      const SizedBox(height: 12),
                      Divider(height: 1, color: palette.hairline),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              'پخش صدا فقط از اکانت فعال',
                              style: TextStyle(
                                color: palette.textPrimary,
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                          MinimalSwitch(
                            palette: palette,
                            value: s.voiceActiveAccountOnly,
                            onChanged: controller.setClassVoiceActiveOnly,
                          ),
                        ],
                      ),
                    ],
                  ),
                ),

                const SizedBox(height: 14),
                Text(
                  'سخنرانان فعال در اتاق (${toPersianDigits(speakers.length)})',
                  style: TextStyle(
                    color: palette.textSecondary,
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                if (speakers.isEmpty)
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
                    decoration: BoxDecoration(
                      color: palette.cardBg,
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: palette.cardBorder),
                    ),
                    child: Text(
                      rt.isConnected
                          ? 'در حال حاضر کسی در میکروفون کلاس صحبت نمی‌کند.'
                          : 'پس از اتصال به کلاس، صدای استاد و سخنرانان اینجا نمایش داده می‌شود.',
                      textAlign: TextAlign.center,
                      style: TextStyle(color: palette.textMuted, fontSize: 12),
                    ),
                  )
                else
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      for (final sp in speakers)
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
                          decoration: BoxDecoration(
                            color: sp.isSpeaking ? palette.accentBg : palette.cardBg,
                            borderRadius: BorderRadius.circular(999),
                            border: Border.all(
                              color: sp.isSpeaking ? palette.accentBorder : palette.cardBorder,
                            ),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                sp.isSpeaking ? Icons.graphic_eq_rounded : Icons.mic_none_rounded,
                                size: 15,
                                color: sp.isSpeaking ? palette.accent : palette.textMuted,
                              ),
                              const SizedBox(width: 6),
                              Text(
                                sp.name,
                                style: TextStyle(
                                  color: sp.isSpeaking ? palette.accentSoft : palette.textPrimary,
                                  fontSize: 12,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ],
                          ),
                        ),
                    ],
                  ),
              ],
            ),
          ),
        );
      },
    ),
  );
}

/// ONE unified compact 46px live voice + active slide preview pill for LiveChatScreen
/// (matches approved Nano Banana Screen 1 — zero double stacked banners!).
class ChatClassMediaStrip extends StatelessWidget {
  const ChatClassMediaStrip({
    super.key,
    required this.controller,
    required this.palette,
    required this.onOpenFullMedia,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onOpenFullMedia;

  @override
  Widget build(BuildContext context) {
    final c = controller;
    final p = palette;
    final rt = c.activeRuntime;
    final speakers = rt.voiceSpeakers;
    final speaking = rt.speakingNow;
    final latest = rt.sharedImages.isNotEmpty ? rt.sharedImages.last : null;
    final showVoice = rt.isConnected || speakers.isNotEmpty;

    if (!showVoice && latest == null) return const SizedBox.shrink();

    final voiceTitle = !c.settings.voiceEnabled
        ? 'صدای کلاس بی‌صدا'
        : (speaking.isNotEmpty
            ? speaking.map((e) => e.name).join('، ')
            : (speakers.isNotEmpty
                ? speakers.first.name
                : 'صدای کلاس فعال (${toPersianDigits((c.settings.voiceVolume * 100).round())}٪)'));

    final slideShort = latest == null
        ? ''
        : (latest.isLive
            ? 'زنده'
            : (latest.pageNum > 0 ? 'ص ${toPersianDigits(latest.pageNum)}' : 'اسلاید'));

    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      child: Container(
        height: 46,
        decoration: BoxDecoration(
          color: p.cardBg,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(
            color: (c.settings.voiceEnabled && speaking.isNotEmpty)
                ? p.accentBorder.withValues(alpha: 0.45)
                : p.cardBorder,
            width: 0.85,
          ),
        ),
        padding: const EdgeInsets.symmetric(horizontal: 10),
        child: Row(
          children: [
            // Right section (start in RTL): Live Voice equalizer + speaker name
            Expanded(
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: () => showClassVoiceControlSheet(context, controller: c, palette: p),
                child: Row(
                  children: [
                    GestureDetector(
                      onTap: () {
                        HapticFeedback.selectionClick();
                        c.setClassVoiceEnabled(!c.settings.voiceEnabled);
                      },
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 6),
                        child: Icon(
                          c.settings.voiceEnabled
                              ? (speaking.isNotEmpty
                                  ? Icons.graphic_eq_rounded
                                  : Icons.volume_up_rounded)
                              : Icons.volume_off_rounded,
                          size: 19,
                          color: c.settings.voiceEnabled
                              ? (speaking.isNotEmpty ? p.accent : p.textSecondary)
                              : p.danger,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        voiceTitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: (c.settings.voiceEnabled && speaking.isNotEmpty)
                              ? p.textPrimary
                              : p.textSecondary,
                          fontSize: 13,
                          fontWeight: speaking.isNotEmpty ? FontWeight.w700 : FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),

            // Left section (end in RTL): Active Slide mini-thumbnail + page pill
            if (latest != null) ...[
              Container(
                width: 1,
                height: 22,
                margin: const EdgeInsets.symmetric(horizontal: 10),
                color: p.hairline,
              ),
              GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: () {
                  HapticFeedback.selectionClick();
                  onOpenFullMedia();
                },
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    ClipRRect(
                      borderRadius: BorderRadius.circular(5),
                      child: Container(
                        width: 36,
                        height: 24,
                        color: Colors.black54,
                        child: Image.memory(
                          latest.imageBytes,
                          fit: BoxFit.cover,
                          gaplessPlayback: true,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Text(
                      slideShort,
                      style: TextStyle(
                        color: p.textSecondary,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(width: 2),
                    Icon(Icons.north_west_rounded, size: 13, color: p.textMuted),
                  ],
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Screen 2: Immersive Class Media Viewer (PDF Slides, Whiteboard WB8, Images & Live Screen Share)
/// Redesigned to exact approved Nano Banana Screen 2 proportions:
/// borderless header, compact live chip, full-bleed stage, centered floating PDF pager pill,
/// thumb-zone Gemini/Save/Share row, and frameless bottom gallery thumbnails.
class ClassMediaScreen extends StatefulWidget {
  const ClassMediaScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onBack,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onBack;

  @override
  State<ClassMediaScreen> createState() => _ClassMediaScreenState();
}

class _ClassMediaScreenState extends State<ClassMediaScreen> {
  final TransformationController _zoomCtrl = TransformationController();
  bool _isZoomed = false;

  @override
  void dispose() {
    _zoomCtrl.dispose();
    super.dispose();
  }

  void _toggleDoubleTapZoom() {
    HapticFeedback.selectionClick();
    if (_isZoomed) {
      _zoomCtrl.value = Matrix4.identity();
      _isZoomed = false;
    } else {
      _zoomCtrl.value = Matrix4.diagonal3Values(2.3, 2.3, 1.0);
      _isZoomed = true;
    }
    setState(() {});
  }

  void _openFullscreenLightbox(SharedClassItem item) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        fullscreenDialog: true,
        builder: (ctx) => _FullscreenSlideLightbox(
          controller: widget.controller,
          initialItem: item,
          palette: widget.palette,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = widget.palette;
    final rt = c.activeRuntime;
    final active = rt.activeSharedItem;
    final status = rt.shareStatus;
    final speaking = rt.speakingNow;

    final subtitleParts = <String>[
      if (active != null) active.kindLabelFa,
      if (rt.roomTitle.isNotEmpty) rt.roomTitle else rt.config.label,
    ];

    return Column(
      children: [
        // 1. Borderless Header
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
          child: Row(
            children: [
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.arrow_forward_rounded,
                tooltip: 'بازگشت به چت زنده',
                size: 38,
                onTap: widget.onBack,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      active != null ? active.title : 'تصاویر و اسلایدهای کلاس',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 15,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      subtitleParts.join(' • '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: p.textMuted, fontSize: 11.5),
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              FrostedIconButton(
                palette: p,
                icon: c.settings.voiceEnabled
                    ? (speaking.isNotEmpty ? Icons.graphic_eq_rounded : Icons.volume_up_rounded)
                    : Icons.volume_off_rounded,
                tooltip: 'کنترل صدای زنده کلاس',
                size: 38,
                active: c.settings.voiceEnabled && speaking.isNotEmpty,
                onTap: () => showClassVoiceControlSheet(context, controller: c, palette: p),
              ),
              const SizedBox(width: 8),
              FrostedIconButton(
                palette: p,
                icon: Icons.refresh_rounded,
                tooltip: 'تازه‌سازی تصویر/PDF کلاس',
                size: 38,
                onTap: () {
                  HapticFeedback.lightImpact();
                  c.refreshActiveSharedContent();
                  ScaffoldMessenger.of(context).showSnackBar(
                    const SnackBar(
                      duration: Duration(seconds: 2),
                      content: Text('درخواست دریافت مجدد اسلاید/تصویر فعال ارسال شد.'),
                    ),
                  );
                },
              ),
            ],
          ),
        ),

        // 2. Slim Live-Screen Toggle Pill + Live Snapshot Chip
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
          child: Row(
            children: [
              GestureDetector(
                onTap: () {
                  HapticFeedback.selectionClick();
                  c.setReceiveScreenShare(!c.settings.receiveScreenShare);
                },
                child: AnimatedContainer(
                  duration: const Duration(milliseconds: 160),
                  height: 30,
                  padding: const EdgeInsets.symmetric(horizontal: 11),
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(
                      color: c.settings.receiveScreenShare ? p.accentBorder : p.cardBorder,
                      width: 0.9,
                    ),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Container(
                        width: 7,
                        height: 7,
                        decoration: BoxDecoration(
                          color: c.settings.receiveScreenShare ? p.accent : p.textMuted,
                          shape: BoxShape.circle,
                        ),
                      ),
                      const SizedBox(width: 7),
                      Text(
                        'صفحه زنده',
                        style: TextStyle(
                          color: c.settings.receiveScreenShare
                              ? p.textPrimary
                              : p.textMuted,
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              if (active != null && active.isLive) ...[
                const SizedBox(width: 8),
                GestureDetector(
                  onTap: () {
                    HapticFeedback.mediumImpact();
                    c.captureLiveScreenSnapshot();
                  },
                  child: Container(
                    height: 30,
                    padding: const EdgeInsets.symmetric(horizontal: 10),
                    decoration: BoxDecoration(
                      color: p.accentBg,
                      borderRadius: BorderRadius.circular(999),
                      border: Border.all(color: p.accentBorder, width: 0.9),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(Icons.camera_alt_rounded, size: 13, color: p.accent),
                        const SizedBox(width: 5),
                        Text(
                          'ثبت اسنپ‌شات',
                          style: TextStyle(
                            color: p.accentSoft,
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
              const Spacer(),
              if (active != null && active.width > 0 && active.height > 0)
                Text(
                  '${active.width}×${active.height}',
                  style: TextStyle(color: p.textMuted, fontSize: 10.5),
                ),
            ],
          ),
        ),

        // 3. Full-Bleed Immersive Slide Stage
        Expanded(
          child: Container(
            width: double.infinity,
            color: p.isDark ? const Color(0xFF0E1014) : const Color(0xFFE9ECF2),
            child: active == null
                ? _buildEmptyOrStatusStage(c, p, status, rt.isConnected)
                : Stack(
                    children: [
                      Positioned.fill(
                        child: GestureDetector(
                          onDoubleTap: _toggleDoubleTapZoom,
                          child: InteractiveViewer(
                            transformationController: _zoomCtrl,
                            minScale: 0.85,
                            maxScale: 5.0,
                            child: Center(
                              child: Image.memory(
                                active.imageBytes,
                                fit: BoxFit.contain,
                                gaplessPlayback: true,
                              ),
                            ),
                          ),
                        ),
                      ),
                      // Floating Top-Left Fullscreen & Fit-Screen Controls
                      Positioned(
                        top: 12,
                        left: 12,
                        child: Row(
                          children: [
                            if (_isZoomed)
                              Padding(
                                padding: const EdgeInsets.only(left: 8),
                                child: _FloatingCircleAction(
                                  icon: Icons.fit_screen_rounded,
                                  tooltip: 'تناسب با صفحه',
                                  onTap: _toggleDoubleTapZoom,
                                ),
                              ),
                            _FloatingCircleAction(
                              icon: Icons.fullscreen_rounded,
                              tooltip: 'نمایش تمام‌صفحه',
                              onTap: () => _openFullscreenLightbox(active),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
          ),
        ),

        // 4. Floating Centered PDF Pager Pill + Thumb-Zone Action Deck
        if (active != null) ...[
          if (active.kind == 'pdf' && active.pageCount > 1)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Center(
                child: Container(
                  height: 36,
                  padding: const EdgeInsets.symmetric(horizontal: 6),
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      IconButton(
                        visualDensity: VisualDensity.compact,
                        padding: EdgeInsets.zero,
                        constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                        tooltip: 'صفحه قبلی',
                        onPressed: active.pageNum > 1
                            ? () => c.requestActivePdfPage(active.ctId, active.pageNum - 1)
                            : null,
                        icon: Icon(
                          Icons.chevron_right_rounded,
                          size: 20,
                          color: active.pageNum > 1 ? p.textPrimary : p.textMuted,
                        ),
                      ),
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        child: Text(
                          'صفحه ${toPersianDigits(active.pageNum)} از ${toPersianDigits(active.pageCount)}',
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      IconButton(
                        visualDensity: VisualDensity.compact,
                        padding: EdgeInsets.zero,
                        constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                        tooltip: 'صفحه بعدی',
                        onPressed: active.pageNum < active.pageCount
                            ? () => c.requestActivePdfPage(active.ctId, active.pageNum + 1)
                            : null,
                        icon: Icon(
                          Icons.chevron_left_rounded,
                          size: 20,
                          color: active.pageNum < active.pageCount ? p.textPrimary : p.textMuted,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),

          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 10),
            child: Row(
              children: [
                Expanded(
                  flex: 5,
                  child: PrimaryGlowButton(
                    palette: p,
                    label: 'تحلیل با جمنای',
                    icon: Icons.auto_awesome_rounded,
                    height: 44,
                    radius: 999,
                    onPressed: () => c.askGeminiAboutSharedImage(active),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  flex: 3,
                  child: GlassPillButton(
                    palette: p,
                    height: 44,
                    radius: 999,
                    icon: Icons.download_rounded,
                    label: 'ذخیره',
                    onPressed: () async {
                      HapticFeedback.lightImpact();
                      final res = await c.saveSharedItemToGallery(active);
                      if (context.mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(
                            content: Text(
                              res.ok
                                  ? '✓ تصویر در گالری ذخیره شد (${res.path})'
                                  : 'خطا در ذخیره تصویر: ${res.error}',
                            ),
                          ),
                        );
                      }
                    },
                  ),
                ),
                const SizedBox(width: 8),
                FrostedIconButton(
                  palette: p,
                  icon: Icons.share_rounded,
                  tooltip: 'اشتراک‌گذاری تصویر',
                  size: 44,
                  onTap: () => c.shareSharedItem(active),
                ),
              ],
            ),
          ),
        ],

        // 5. Frameless Bottom Slide Gallery Strip
        Container(
          decoration: BoxDecoration(
            border: Border(top: BorderSide(color: p.hairline)),
          ),
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Text(
                    'گالری کلاس (${toPersianDigits(rt.sharedImages.length)})',
                    style: TextStyle(
                      color: p.textSecondary,
                      fontSize: 12.5,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const Spacer(),
                  if (rt.sharedImages.isNotEmpty)
                    GestureDetector(
                      onTap: () {
                        HapticFeedback.lightImpact();
                        c.clearActiveSharedImages();
                      },
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 2),
                        child: Text(
                          'پاک کردن',
                          style: TextStyle(
                            color: p.textMuted,
                            fontSize: 12,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                ],
              ),
              const SizedBox(height: 8),
              if (rt.sharedImages.isEmpty)
                Text(
                  'تصاویر و اسلایدهای دریافتی این کلاس اینجا ذخیره می‌شوند.',
                  style: TextStyle(color: p.textMuted, fontSize: 11.5),
                )
              else
                SizedBox(
                  height: 66,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    itemCount: rt.sharedImages.length,
                    separatorBuilder: (_, _) => const SizedBox(width: 8),
                    itemBuilder: (ctx, idx) {
                      final item = rt.sharedImages[rt.sharedImages.length - 1 - idx];
                      final isSel = active?.id == item.id;
                      final badgeText = item.isLive
                          ? 'زنده'
                          : (item.pageNum > 0
                              ? 'ص ${toPersianDigits(item.pageNum)}'
                              : toPersianDigits(rt.sharedImages.length - idx));
                      return GestureDetector(
                        onTap: () {
                          HapticFeedback.selectionClick();
                          _zoomCtrl.value = Matrix4.identity();
                          _isZoomed = false;
                          c.selectSharedItem(item.id);
                        },
                        child: AnimatedContainer(
                          duration: const Duration(milliseconds: 160),
                          width: 96,
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(11),
                            border: Border.all(
                              color: isSel ? p.accent : p.cardBorder,
                              width: isSel ? 2.0 : 0.9,
                            ),
                          ),
                          child: ClipRRect(
                            borderRadius: BorderRadius.circular(9.5),
                            child: Stack(
                              fit: StackFit.expand,
                              children: [
                                Container(
                                  color: Colors.black38,
                                  child: Image.memory(
                                    item.imageBytes,
                                    fit: BoxFit.cover,
                                    gaplessPlayback: true,
                                  ),
                                ),
                                Positioned(
                                  bottom: 4,
                                  left: 0,
                                  right: 0,
                                  child: Center(
                                    child: Container(
                                      padding: const EdgeInsets.symmetric(
                                          horizontal: 7, vertical: 2),
                                      decoration: BoxDecoration(
                                        color: Colors.black.withValues(alpha: 0.72),
                                        borderRadius: BorderRadius.circular(999),
                                      ),
                                      child: Text(
                                        badgeText,
                                        style: TextStyle(
                                          color: isSel ? p.accentSoft : Colors.white,
                                          fontSize: 10,
                                          fontWeight: FontWeight.w700,
                                        ),
                                      ),
                                    ),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      );
                    },
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildEmptyOrStatusStage(
    AppController c,
    AppPalette p,
    SharedMediaStatus status,
    bool isConnected,
  ) {
    final isLoading = status.status == 'loading';
    final isError = status.status == 'error';
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (isLoading)
              SizedBox(
                width: 38,
                height: 38,
                child: CircularProgressIndicator(color: p.accent, strokeWidth: 2.8),
              )
            else
              Container(
                width: 60,
                height: 60,
                decoration: BoxDecoration(
                  color: isError ? p.dangerBg : p.cardBg,
                  shape: BoxShape.circle,
                ),
                child: Icon(
                  isError ? Icons.error_outline_rounded : Icons.photo_library_outlined,
                  size: 28,
                  color: isError ? p.danger : p.textMuted,
                ),
              ),
            const SizedBox(height: 14),
            Text(
              isLoading
                  ? 'در حال دریافت محتوای کلاس...'
                  : (isError ? 'دریافت تصویر با خطا مواجه شد' : 'تصویری برای نمایش وجود ندارد'),
              textAlign: TextAlign.center,
              style: TextStyle(
                color: p.textPrimary,
                fontSize: 15,
                fontWeight: FontWeight.w800,
              ),
            ),
            const SizedBox(height: 8),
            Text(
              status.text.isNotEmpty
                  ? status.text
                  : 'به‌محض اشتراک‌گذاری اسلاید، PDF، وایت‌بورد یا صفحه نمایش استاد در کلاس، به‌صورت خودکار اینجا نمایش داده می‌شود.',
              textAlign: TextAlign.center,
              style: TextStyle(color: p.textMuted, fontSize: 12.5, height: 1.6),
            ),
            if (isConnected) ...[
              const SizedBox(height: 16),
              GlassPillButton(
                palette: p,
                height: 40,
                radius: 999,
                icon: Icons.refresh_rounded,
                label: 'بررسی و دریافت مجدد',
                active: isError,
                onPressed: c.refreshActiveSharedContent,
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _FloatingCircleAction extends StatelessWidget {
  const _FloatingCircleAction({
    required this.icon,
    required this.tooltip,
    required this.onTap,
  });

  final IconData icon;
  final String tooltip;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: Material(
        color: Colors.black.withValues(alpha: 0.62),
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: onTap,
          child: SizedBox(
            width: 36,
            height: 36,
            child: Icon(icon, size: 19, color: Colors.white),
          ),
        ),
      ),
    );
  }
}

class _FullscreenSlideLightbox extends StatelessWidget {
  const _FullscreenSlideLightbox({
    required this.controller,
    required this.initialItem,
    required this.palette,
  });

  final AppController controller;
  final SharedClassItem initialItem;
  final AppPalette palette;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) {
        final cur = controller.activeRuntime.activeSharedItem ?? initialItem;
        return Scaffold(
          backgroundColor: Colors.black,
          appBar: AppBar(
            backgroundColor: Colors.black.withValues(alpha: 0.78),
            foregroundColor: Colors.white,
            title: Text(
              cur.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w700),
            ),
            actions: [
              if (cur.kind == 'pdf' && cur.pageCount > 1)
                Center(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 10),
                    child: Text(
                      '${toPersianDigits(cur.pageNum)}/${toPersianDigits(cur.pageCount)}',
                      style: TextStyle(
                        color: palette.accent,
                        fontSize: 13,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                ),
              IconButton(
                tooltip: 'ذخیره در گالری',
                icon: const Icon(Icons.download_rounded),
                onPressed: () async {
                  final res = await controller.saveSharedItemToGallery(cur);
                  if (context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(
                        content: Text(res.ok ? '✓ ذخیره شد (${res.path})' : 'خطا: ${res.error}'),
                      ),
                    );
                  }
                },
              ),
            ],
          ),
          body: InteractiveViewer(
            minScale: 0.75,
            maxScale: 6.0,
            child: Center(
              child: Image.memory(
                cur.imageBytes,
                fit: BoxFit.contain,
                gaplessPlayback: true,
              ),
            ),
          ),
        );
      },
    );
  }
}
