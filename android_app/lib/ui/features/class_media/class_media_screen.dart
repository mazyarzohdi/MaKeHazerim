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
        final ms = rt.micState;

        return SafeArea(
          top: false,
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 22),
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

                // My Microphone & Raise Hand Card (always visible so users find it immediately)
                GlassCard(
                  key: const Key('voice_sheet_my_mic_card'),
                  palette: palette,
                  radius: 16,
                  borderColor: rt.isConnected && ms.micConnected && !ms.micMuted
                      ? palette.accentBorder
                      : palette.cardBorder,
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Container(
                            width: 36,
                            height: 36,
                            decoration: BoxDecoration(
                              color: rt.isConnected && ms.micConnected && !ms.micMuted
                                  ? palette.accentBg
                                  : (rt.isConnected && ms.micConnected && ms.micMuted
                                      ? palette.dangerBg
                                      : palette.inputBg),
                              shape: BoxShape.circle,
                            ),
                            child: Icon(
                              rt.isConnected && ms.micConnected && ms.micMuted
                                  ? Icons.mic_off_rounded
                                  : Icons.mic_rounded,
                              size: 19,
                              color: rt.isConnected && ms.micConnected && !ms.micMuted
                                  ? palette.accent
                                  : (rt.isConnected && ms.micConnected && ms.micMuted
                                      ? palette.danger
                                      : palette.textSecondary),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'میکروفون و اجازه صحبت شما',
                                  style: TextStyle(
                                    color: palette.textPrimary,
                                    fontSize: 13.5,
                                    fontWeight: FontWeight.w800,
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  !rt.isConnected
                                      ? 'پس از اتصال به کلاس می‌توانید دست بالا ببرید و صحبت کنید'
                                      : (ms.micConnected
                                          ? (ms.micMuted
                                              ? 'میکروفون وصل اما بی‌صدا است'
                                              : 'میکروفون وصل و صدای شما در حال ارسال است')
                                          : (ms.hasMicRights
                                              ? '✓ دسترسی میکروفون از طرف میزبان فعال است'
                                              : '⏳ برای صحبت ابتدا از میزبان اجازه بگیرید')),
                                  style: TextStyle(
                                    color: !rt.isConnected
                                        ? palette.textMuted
                                        : (ms.hasMicRights || ms.micConnected
                                            ? palette.success
                                            : palette.warn),
                                    fontSize: 11.5,
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                      if (rt.isConnected && ms.micConnected && !ms.micMuted) ...[
                        const SizedBox(height: 10),
                        ClipRRect(
                          borderRadius: BorderRadius.circular(999),
                          child: LinearProgressIndicator(
                            value: ms.micLevel.clamp(0.05, 1.0),
                            minHeight: 5,
                            backgroundColor: palette.inputBg,
                            valueColor: AlwaysStoppedAnimation<Color>(palette.accent),
                          ),
                        ),
                      ],
                      const SizedBox(height: 12),
                      GlassPillButton(
                        palette: palette,
                        expand: true,
                        height: 40,
                        radius: 12,
                        active: rt.isConnected && ms.handRaised,
                        icon: (rt.isConnected && ms.handRaised)
                            ? Icons.back_hand_rounded
                            : Icons.back_hand_outlined,
                        label: (rt.isConnected && ms.handRaised)
                            ? 'پایین آوردن دست (لغو درخواست)'
                            : 'درخواست اجازه صحبت از میزبان (دست بالا)',
                        onPressed: () {
                          if (!rt.isConnected) {
                            showActionToast(
                              context,
                              palette,
                              'ابتدا به یک کلاس متصل شوید تا درخواست اجازه صحبت ارسال شود',
                              isSuccess: false,
                            );
                            return;
                          }
                          final wasUp = ms.handRaised;
                          final ok = controller.toggleHandRaised(rt.config.id);
                          if (ok) {
                            showActionToast(
                              context,
                              palette,
                              wasUp
                                  ? 'دست شما پایین آورده شد'
                                  : 'درخواست اجازه صحبت برای میزبان ارسال شد',
                              isSuccess: !wasUp,
                            );
                          }
                        },
                      ),
                      const SizedBox(height: 8),
                      if (rt.isConnected && ms.micConnected)
                        Row(
                          children: [
                            Expanded(
                              flex: 3,
                              child: PrimaryGlowButton(
                                palette: palette,
                                height: 42,
                                radius: 12,
                                danger: !ms.micMuted,
                                icon: ms.micMuted ? Icons.mic_rounded : Icons.mic_off_rounded,
                                label: ms.micMuted ? 'وصل میکروفون' : 'بی‌صدا کردن (Mute)',
                                onPressed: () {
                                  final wasMuted = ms.micMuted;
                                  controller.toggleClassMicMute(rt.config.id);
                                  showActionToast(
                                    context,
                                    palette,
                                    wasMuted ? 'میکروفون شما وصل شد 🎙' : 'میکروفون بی‌صدا شد 🔇',
                                    isSuccess: wasMuted,
                                  );
                                },
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              flex: 2,
                              child: GlassPillButton(
                                palette: palette,
                                height: 42,
                                radius: 12,
                                color: palette.danger,
                                borderColor: palette.dangerBorder,
                                bgColor: palette.dangerBg,
                                icon: Icons.call_end_rounded,
                                label: 'قطع میکروفون',
                                onPressed: () async {
                                  await controller.disconnectClassMic(rt.config.id);
                                  if (context.mounted) {
                                    showActionToast(
                                      context,
                                      palette,
                                      'اتصال میکروفون قطع شد',
                                      isSuccess: false,
                                    );
                                  }
                                },
                              ),
                            ),
                          ],
                        )
                      else
                        PrimaryGlowButton(
                          palette: palette,
                          height: 42,
                          radius: 12,
                          loading: rt.isConnected && ms.micConnecting,
                          icon: Icons.mic_rounded,
                          label: !rt.isConnected
                              ? 'پس از اتصال به کلاس فعال می‌شود'
                              : (ms.hasMicRights
                                  ? 'اتصال میکروفون و شروع صحبت'
                                  : 'منتظر تایید دسترسی میکروفون توسط میزبان'),
                          onPressed: (rt.isConnected && ms.hasMicRights)
                              ? () async {
                                  final err = await controller.connectClassMic(rt.config.id);
                                  if (context.mounted) {
                                    showActionToast(
                                      context,
                                      palette,
                                      err ?? 'در حال اتصال میکروفون به کلاس...',
                                      isSuccess: err == null,
                                    );
                                  }
                                }
                              : null,
                        ),
                    ],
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
                      onChanged: (v) {
                        controller.setClassVoiceEnabled(v);
                        showActionToast(
                          context,
                          palette,
                          v ? 'صدای زنده کلاس روشن شد' : 'صدای زنده کلاس بی‌صدا شد',
                          isSuccess: v,
                        );
                      },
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
                            onChanged: (v) {
                              controller.setClassVoiceActiveOnly(v);
                              showActionToast(
                                context,
                                palette,
                                v
                                    ? 'پخش صدا فقط برای اکانت فعال تنظیم شد'
                                    : 'پخش صدا برای همه اکانت‌ها فعال شد',
                                isSuccess: v,
                              );
                            },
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
                          errorBuilder: (_, _, _) => Icon(
                            Icons.broken_image_outlined,
                            size: 16,
                            color: p.textMuted,
                          ),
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
  final ScrollController _thumbScrollCtrl = ScrollController();
  bool _isZoomed = false;
  String _lastRenderedItemId = '';

  @override
  void dispose() {
    _zoomCtrl.dispose();
    _thumbScrollCtrl.dispose();
    super.dispose();
  }

  void _resetZoomIfItemChanged(String? currentId, int activeIdx) {
    final id = currentId ?? '';
    if (id == _lastRenderedItemId) return;
    _lastRenderedItemId = id;
    _zoomCtrl.value = Matrix4.identity();
    _isZoomed = false;
    if (activeIdx >= 0) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || !_thumbScrollCtrl.hasClients) return;
        const itemExtent = 104.0;
        final target = (activeIdx * itemExtent - 60.0)
            .clamp(0.0, _thumbScrollCtrl.position.maxScrollExtent);
        _thumbScrollCtrl.animateTo(
          target,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      });
    }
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
    final sortedItems = c.sortedActiveSharedItems();
    final activeIdx = c.activeSharedSortedIndex();
    final active = (activeIdx >= 0 && activeIdx < sortedItems.length)
        ? sortedItems[activeIdx]
        : rt.activeSharedItem;
    _resetZoomIfItemChanged(active?.id, activeIdx);
    final status = rt.shareStatus;
    final speaking = rt.speakingNow;
    final hasNewerSlide = !c.followInstructor &&
        rt.sharedImages.isNotEmpty &&
        active != null &&
        rt.sharedImages.last.id != active.id;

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

        // 3. Full-Bleed Immersive Slide Stage (with swipe + guaranteed zoom reset on switch)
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
                          onHorizontalDragEnd: !_isZoomed && sortedItems.length > 1
                              ? (details) {
                                  final v = details.primaryVelocity ?? 0;
                                  // RTL natural swipe: swipe left -> prev, swipe right -> next (or vice versa)
                                  if (v > 240) {
                                    HapticFeedback.selectionClick();
                                    c.stepGallery(1);
                                  } else if (v < -240) {
                                    HapticFeedback.selectionClick();
                                    c.stepGallery(-1);
                                  }
                                }
                              : null,
                          child: InteractiveViewer(
                            transformationController: _zoomCtrl,
                            minScale: 0.85,
                            maxScale: 5.0,
                            onInteractionEnd: (_) {
                              final sc = _zoomCtrl.value.getMaxScaleOnAxis();
                              final z = sc > 1.05;
                              if (z != _isZoomed) setState(() => _isZoomed = z);
                            },
                            child: Center(
                              child: Image.memory(
                                active.imageBytes,
                                key: ValueKey<String>(active.id),
                                fit: BoxFit.contain,
                                gaplessPlayback: true,
                                errorBuilder: (_, _, _) => Column(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Icon(Icons.broken_image_outlined, size: 38, color: p.textMuted),
                                    const SizedBox(height: 8),
                                    Text(
                                      'خطا در نمایش این تصویر — از دکمه‌های قبلی/بعدی استفاده کنید',
                                      style: TextStyle(color: p.textMuted, fontSize: 12),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                      if (hasNewerSlide)
                        Positioned(
                          top: 12,
                          right: 12,
                          child: GestureDetector(
                            onTap: () {
                              HapticFeedback.selectionClick();
                              c.jumpToLatestSharedItem();
                            },
                            child: Container(
                              padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 6),
                              decoration: BoxDecoration(
                                color: p.accent,
                                borderRadius: BorderRadius.circular(999),
                              ),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(Icons.fiber_manual_record_rounded,
                                      size: 10, color: p.onAccent),
                                  const SizedBox(width: 5),
                                  Text(
                                    'اسلاید جدید • مشاهده',
                                    style: TextStyle(
                                      color: p.onAccent,
                                      fontSize: 11,
                                      fontWeight: FontWeight.w800,
                                    ),
                                  ),
                                ],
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

        // 4. Thumb-Zone 44dp Prev/Next Controls + PDF Pager + Quick Action Deck
        if (active != null) ...[
          if (sortedItems.length > 1)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 0),
              child: Row(
                children: [
                  Expanded(
                    child: GlassPillButton(
                      palette: p,
                      height: 44,
                      radius: 999,
                      icon: Icons.chevron_right_rounded,
                      label: 'قبلی',
                      active: activeIdx > 0,
                      onPressed: activeIdx > 0
                          ? () {
                              HapticFeedback.selectionClick();
                              c.stepGallery(-1);
                            }
                          : null,
                    ),
                  ),
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 10),
                    child: Text(
                      'صفحه ${toPersianDigits(activeIdx + 1)} از ${toPersianDigits(sortedItems.length)}',
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 12.5,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  ),
                  Expanded(
                    child: GlassPillButton(
                      palette: p,
                      height: 44,
                      radius: 999,
                      icon: Icons.chevron_left_rounded,
                      label: 'بعدی',
                      active: activeIdx < sortedItems.length - 1,
                      onPressed: activeIdx < sortedItems.length - 1
                          ? () {
                              HapticFeedback.selectionClick();
                              c.stepGallery(1);
                            }
                          : null,
                    ),
                  ),
                ],
              ),
            ),

          if (active.kind == 'pdf' && active.pageCount > 1)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Center(
                child: Container(
                  height: 38,
                  padding: const EdgeInsets.symmetric(horizontal: 8),
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      TextButton.icon(
                        style: TextButton.styleFrom(
                          padding: const EdgeInsets.symmetric(horizontal: 8),
                          minimumSize: const Size(0, 32),
                        ),
                        onPressed: active.pageNum > 1
                            ? () => c.requestActivePdfPage(active.ctId, active.pageNum - 1)
                            : null,
                        icon: Icon(
                          Icons.chevron_right_rounded,
                          size: 18,
                          color: active.pageNum > 1 ? p.accent : p.textMuted,
                        ),
                        label: Text(
                          'صفحه قبلی',
                          style: TextStyle(
                            color: active.pageNum > 1 ? p.textPrimary : p.textMuted,
                            fontSize: 11.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 6),
                        child: Text(
                          '${toPersianDigits(active.pageNum)} / ${toPersianDigits(active.pageCount)}',
                          style: TextStyle(
                            color: p.accentSoft,
                            fontSize: 12.5,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      TextButton(
                        style: TextButton.styleFrom(
                          padding: const EdgeInsets.symmetric(horizontal: 8),
                          minimumSize: const Size(0, 32),
                        ),
                        onPressed: active.pageNum < active.pageCount
                            ? () => c.requestActivePdfPage(active.ctId, active.pageNum + 1)
                            : null,
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Text(
                              'صفحه بعدی',
                              style: TextStyle(
                                color: active.pageNum < active.pageCount
                                    ? p.textPrimary
                                    : p.textMuted,
                                fontSize: 11.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            Icon(
                              Icons.chevron_left_rounded,
                              size: 18,
                              color: active.pageNum < active.pageCount ? p.accent : p.textMuted,
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),

          SizedBox(
            height: 64,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
              children: [
                PrimaryGlowButton(
                  palette: p,
                  fullWidth: false,
                  label: 'پرسش از جمنای',
                  icon: Icons.auto_awesome_rounded,
                  height: 44,
                  radius: 999,
                  onPressed: () => c.askGeminiAboutSharedImage(active),
                ),
                const SizedBox(width: 8),
                GlassPillButton(
                  palette: p,
                  height: 44,
                  radius: 999,
                  active: c.settings.voiceEnabled && speaking.isNotEmpty,
                  color: !c.settings.voiceEnabled ? p.danger : null,
                  borderColor: !c.settings.voiceEnabled ? p.dangerBorder : null,
                  bgColor: !c.settings.voiceEnabled ? p.dangerBg : null,
                  icon: c.settings.voiceEnabled
                      ? (speaking.isNotEmpty ? Icons.graphic_eq_rounded : Icons.volume_up_rounded)
                      : Icons.volume_off_rounded,
                  label: c.settings.voiceEnabled ? 'صدای کلاس' : 'صدا: بی‌صدا',
                  onPressed: () => showClassVoiceControlSheet(context, controller: c, palette: p),
                ),
                const SizedBox(width: 8),
                GlassPillButton(
                  palette: p,
                  height: 44,
                  radius: 999,
                  icon: Icons.download_rounded,
                  label: 'ذخیره',
                  onPressed: () async {
                    HapticFeedback.lightImpact();
                    final res = await c.saveSharedItemToGallery(active);
                    if (context.mounted) {
                      showActionToast(
                        context,
                        p,
                        res.ok
                            ? 'تصویر در گالری ذخیره شد'
                            : 'خطا در ذخیره تصویر: ${res.error}',
                        isSuccess: res.ok,
                      );
                    }
                  },
                ),
                const SizedBox(width: 8),
                GlassPillButton(
                  palette: p,
                  height: 44,
                  radius: 999,
                  icon: Icons.share_rounded,
                  label: 'اشتراک',
                  onPressed: () => c.shareSharedItem(active),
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
                    'گالری کلاس (${toPersianDigits(sortedItems.length)})',
                    style: TextStyle(
                      color: p.textSecondary,
                      fontSize: 12.5,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const Spacer(),
                  if (sortedItems.length > 1)
                    GestureDetector(
                      onTap: () {
                        HapticFeedback.selectionClick();
                        c.cycleGallerySortMode();
                        final label = switch (c.gallerySortMode) {
                          'newest' => 'جدیدترین',
                          'oldest' => 'قدیمی‌ترین',
                          _ => 'هوشمند',
                        };
                        showActionToast(context, p, 'ترتیب گالری روی «$label» تنظیم شد');
                      },
                      child: Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                        margin: const EdgeInsets.only(left: 8),
                        decoration: BoxDecoration(
                          color: p.cardBg,
                          borderRadius: BorderRadius.circular(999),
                          border: Border.all(color: p.cardBorder),
                        ),
                        child: Text(
                          switch (c.gallerySortMode) {
                            'newest' => 'ترتیب: جدیدترین',
                            'oldest' => 'ترتیب: قدیمی‌ترین',
                            _ => 'ترتیب: هوشمند',
                          },
                          style: TextStyle(
                            color: p.accentSoft,
                            fontSize: 10.5,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ),
                  if (sortedItems.isNotEmpty)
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
              if (sortedItems.isEmpty)
                Text(
                  'تصاویر و اسلایدهای دریافتی این کلاس اینجا ذخیره می‌شوند.',
                  style: TextStyle(color: p.textMuted, fontSize: 11.5),
                )
              else
                SizedBox(
                  height: 68,
                  child: ListView.separated(
                    controller: _thumbScrollCtrl,
                    scrollDirection: Axis.horizontal,
                    itemCount: sortedItems.length,
                    separatorBuilder: (_, _) => const SizedBox(width: 8),
                    itemBuilder: (ctx, idx) {
                      final item = sortedItems[idx];
                      final isSel = active?.id == item.id;
                      final badgeText = item.isLive
                          ? 'زنده'
                          : (item.pageNum > 0
                              ? 'ص ${toPersianDigits(item.pageNum)}'
                              : '#${toPersianDigits(idx + 1)}');
                      return GestureDetector(
                        onTap: () {
                          HapticFeedback.selectionClick();
                          _zoomCtrl.value = Matrix4.identity();
                          _isZoomed = false;
                          c.selectSharedItem(item.id, userTriggered: true);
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
                                    errorBuilder: (_, _, _) => Icon(
                                      Icons.broken_image_outlined,
                                      size: 20,
                                      color: p.textMuted,
                                    ),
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

class _FullscreenSlideLightbox extends StatefulWidget {
  const _FullscreenSlideLightbox({
    required this.controller,
    required this.initialItem,
    required this.palette,
  });

  final AppController controller;
  final SharedClassItem initialItem;
  final AppPalette palette;

  @override
  State<_FullscreenSlideLightbox> createState() => _FullscreenSlideLightboxState();
}

class _FullscreenSlideLightboxState extends State<_FullscreenSlideLightbox> {
  final TransformationController _zoomCtrl = TransformationController();
  String _lastId = '';

  @override
  void dispose() {
    _zoomCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: widget.controller,
      builder: (context, _) {
        final items = widget.controller.sortedActiveSharedItems();
        final idx = widget.controller.activeSharedSortedIndex();
        final cur = (idx >= 0 && idx < items.length)
            ? items[idx]
            : (widget.controller.activeRuntime.activeSharedItem ?? widget.initialItem);
        if (cur.id != _lastId) {
          _lastId = cur.id;
          _zoomCtrl.value = Matrix4.identity();
        }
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
              if (items.length > 1)
                Center(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 10),
                    child: Text(
                      '${toPersianDigits(idx + 1)}/${toPersianDigits(items.length)}',
                      style: TextStyle(
                        color: widget.palette.accent,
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
                  final res = await widget.controller.saveSharedItemToGallery(cur);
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
          body: Stack(
            children: [
              Positioned.fill(
                child: InteractiveViewer(
                  transformationController: _zoomCtrl,
                  minScale: 0.75,
                  maxScale: 6.0,
                  child: Center(
                    child: Image.memory(
                      cur.imageBytes,
                      key: ValueKey<String>(cur.id),
                      fit: BoxFit.contain,
                      gaplessPlayback: true,
                      errorBuilder: (_, _, _) => const Icon(
                        Icons.broken_image_outlined,
                        color: Colors.white54,
                        size: 42,
                      ),
                    ),
                  ),
                ),
              ),
              if (items.length > 1)
                Positioned(
                  bottom: 22,
                  left: 20,
                  right: 20,
                  child: SafeArea(
                    top: false,
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        ElevatedButton.icon(
                          style: ElevatedButton.styleFrom(
                            backgroundColor: Colors.black.withValues(alpha: 0.72),
                            foregroundColor: Colors.white,
                            disabledForegroundColor: Colors.white38,
                            shape: const StadiumBorder(),
                          ),
                          onPressed: idx > 0
                              ? () {
                                  HapticFeedback.selectionClick();
                                  widget.controller.stepGallery(-1);
                                }
                              : null,
                          icon: const Icon(Icons.chevron_right_rounded, size: 20),
                          label: const Text('قبلی'),
                        ),
                        ElevatedButton(
                          style: ElevatedButton.styleFrom(
                            backgroundColor: Colors.black.withValues(alpha: 0.72),
                            foregroundColor: Colors.white,
                            disabledForegroundColor: Colors.white38,
                            shape: const StadiumBorder(),
                          ),
                          onPressed: idx < items.length - 1
                              ? () {
                                  HapticFeedback.selectionClick();
                                  widget.controller.stepGallery(1);
                                }
                              : null,
                          child: const Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text('بعدی'),
                              SizedBox(width: 4),
                              Icon(Icons.chevron_left_rounded, size: 20),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
            ],
          ),
        );
      },
    );
  }
}
