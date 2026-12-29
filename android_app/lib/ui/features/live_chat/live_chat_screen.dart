import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/bot_controls_section.dart';
import '../../core/widgets/glass_widgets.dart';
import '../class_media/class_media_screen.dart';

/// Screen 1: Live Chat — Obsidian Calm & Solar Gold minimalist redesign.
/// Features borderless top bar with tappable account selector, conditional top-left
/// Vadana login button, ONE unified live voice & slide bar, text-only gold-underlined
/// filters, airy borderless chat bubbles, and a sleek floating pill composer.
class LiveChatScreen extends StatefulWidget {
  const LiveChatScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onOpenGeminiQuick,
    required this.onOpenConnection,
    required this.onOpenClassMedia,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onOpenGeminiQuick;
  final VoidCallback onOpenConnection;
  final VoidCallback onOpenClassMedia;

  @override
  State<LiveChatScreen> createState() => _LiveChatScreenState();
}

class _LiveChatScreenState extends State<LiveChatScreen> {
  final TextEditingController _msgCtrl = TextEditingController();
  final TextEditingController _searchCtrl = TextEditingController();
  final ScrollController _scrollCtrl = ScrollController();
  bool _showSearch = false;
  bool _showEmoji = false;
  bool _showScrollToBottom = false;

  @override
  void initState() {
    super.initState();
    _scrollCtrl.addListener(_onScroll);
  }

  void _onScroll() {
    if (!_scrollCtrl.hasClients) return;
    // Because ListView has reverse: true, offset 0 is the BOTTOM (newest message).
    final shouldShow = _scrollCtrl.offset > 140;
    if (shouldShow != _showScrollToBottom) {
      setState(() => _showScrollToBottom = shouldShow);
    }
  }

  void _scrollToBottom({bool animate = true}) {
    if (!_scrollCtrl.hasClients) return;
    if (animate) {
      _scrollCtrl.animateTo(
        0.0,
        duration: const Duration(milliseconds: 220),
        curve: Curves.easeOut,
      );
    } else {
      _scrollCtrl.jumpTo(0.0);
    }
  }

  static const List<String> _quickReplies = [
    'سلام استاد، خسته نباشید',
    'حاضرم، ممنون استاد',
    'صدای میکروفون خوبه و اسلاید واضحه',
    'بله استاد ✅',
    '👋',
    '🙏',
    '👍',
    '✅',
  ];

  static const List<Color> _senderColors = [
    Color(0xFF93C5FD),
    Color(0xFFC4B5FD),
    Color(0xFFF9A8D4),
    Color(0xFF6EE7B7),
    Color(0xFFFCD34D),
  ];

  @override
  void dispose() {
    _scrollCtrl.removeListener(_onScroll);
    _msgCtrl.dispose();
    _searchCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  void _send() {
    final text = _msgCtrl.text.trim();
    if (text.isEmpty) return;
    HapticFeedback.lightImpact();
    final ok = widget.controller.sendManualChatMessage(text);
    if (ok) {
      _msgCtrl.clear();
      setState(() => _showEmoji = false);
      Future<void>.delayed(const Duration(milliseconds: 80), () {
        if (mounted) _scrollToBottom(animate: true);
      });
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('ابتدا از دکمه «اتصال و تایمر» به کلاس متصل شوید.')),
      );
    }
  }

  void _showOldChatsSheet(AppController c, AppPalette p) {
    HapticFeedback.lightImpact();
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: p.bgElevated,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) => ListenableBuilder(
        listenable: c,
        builder: (ctx, _) {
          final sessions = c.getOldChatSessions();
          return SafeArea(
            top: false,
            child: SizedBox(
              height: MediaQuery.sizeOf(ctx).height * 0.68,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Center(
                      child: Container(
                        width: 38,
                        height: 4,
                        decoration: BoxDecoration(
                          color: p.textMuted.withValues(alpha: 0.35),
                          borderRadius: BorderRadius.circular(999),
                        ),
                      ),
                    ),
                    const SizedBox(height: 14),
                    Row(
                      children: [
                        Icon(Icons.history_rounded, color: p.accent, size: 20),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            'چت‌های قدیمی (${toPersianDigits(sessions.length)} جلسه)',
                            style: TextStyle(
                              color: p.textPrimary,
                              fontSize: 15,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                        if (sessions.isNotEmpty)
                          TextButton(
                            onPressed: () async {
                              await c.clearSavedChatHistory();
                              if (ctx.mounted) Navigator.of(ctx).pop();
                            },
                            child: Text(
                              'پاک کردن تاریخچه',
                              style: TextStyle(color: p.danger, fontSize: 12),
                            ),
                          ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Expanded(
                      child: sessions.isEmpty
                          ? Center(
                              child: Text(
                                'هنوز چت ذخیره‌شده‌ای وجود ندارد.\nپس از اتصال به کلاس، پیام‌ها خودکار ذخیره می‌شوند.',
                                textAlign: TextAlign.center,
                                style: TextStyle(color: p.textMuted, fontSize: 12.5, height: 1.6),
                              ),
                            )
                          : ListView.separated(
                              itemCount: sessions.length,
                              separatorBuilder: (_, _) => const SizedBox(height: 8),
                              itemBuilder: (_, i) {
                                final s = sessions[i];
                                return GlassCard(
                                  palette: p,
                                  radius: 14,
                                  padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                                  child: InkWell(
                                    onTap: () {
                                      c.loadOldChatSessionIntoFeed(s.id);
                                      Navigator.of(ctx).pop();
                                      Future<void>.delayed(
                                        const Duration(milliseconds: 80),
                                        () {
                                          if (mounted) _scrollToBottom(animate: false);
                                        },
                                      );
                                    },
                                    child: Row(
                                      children: [
                                        Expanded(
                                          child: Column(
                                            crossAxisAlignment: CrossAxisAlignment.start,
                                            children: [
                                              Text(
                                                s.title,
                                                maxLines: 1,
                                                overflow: TextOverflow.ellipsis,
                                                style: TextStyle(
                                                  color: p.textPrimary,
                                                  fontSize: 13.5,
                                                  fontWeight: FontWeight.w700,
                                                ),
                                              ),
                                              const SizedBox(height: 3),
                                              Text(
                                                '${toPersianDigits(s.jalaliDate)} • ${toPersianDigits(s.startedAt)} • ${toPersianDigits(s.messageCount)} پیام',
                                                style: TextStyle(color: p.textMuted, fontSize: 11.5),
                                              ),
                                            ],
                                          ),
                                        ),
                                        Icon(Icons.chevron_left_rounded, color: p.accent, size: 20),
                                      ],
                                    ),
                                  ),
                                );
                              },
                            ),
                    ),
                  ],
                ),
              ),
            ),
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = widget.palette;
    final rt = c.activeRuntime;
    final messages = c.filteredActiveMessages();
    final otherUnread = c.allRuntimes
        .where((r) => r.config.id != rt.config.id)
        .fold<int>(0, (sum, r) => sum + r.unreadCount);

    final statusSummary = rt.isConnected
        ? 'متصل • \u200F${toPersianDigits(rt.onlineUsers)} کاربر'
        : rt.connStatusText;
    final botActive = rt.config.autoRepeat ||
        (rt.config.greetingEnabled && rt.config.greetingText.trim().isNotEmpty);
    final voiceLive = c.settings.voiceEnabled && rt.isConnected;
    final speakingNow = rt.speakingNow.isNotEmpty;
    final ms = rt.micState;

    return Column(
      children: [
        // 1. Clean Minimalist Top Bar (Title + Live Status | Account Pill + Search + Login)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
          child: Row(
            children: [
              BrandLogoBadge(palette: p, size: 32),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      rt.roomTitle.isNotEmpty ? rt.roomTitle : appNameFa,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: p.textPrimary,
                        fontSize: 16,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Row(
                      children: [
                        Container(
                          width: 7,
                          height: 7,
                          decoration: BoxDecoration(
                            color: rt.isConnected
                                ? p.success
                                : (rt.isBusyConnecting ? p.warn : p.textMuted),
                            shape: BoxShape.circle,
                          ),
                        ),
                        const SizedBox(width: 6),
                        Flexible(
                          child: Text(
                            statusSummary,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              color: p.textSecondary,
                              fontSize: 11.5,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 6),
              // Explicit Account Switcher Pill
              GestureDetector(
                key: const Key('live_chat_account_pill'),
                onTap: () => showAccountSwitcherSheet(context, controller: c, palette: p),
                child: Container(
                  height: 34,
                  padding: const EdgeInsets.symmetric(horizontal: 10),
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 78),
                        child: Text(
                          rt.config.label,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: p.textPrimary,
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      if (otherUnread > 0) ...[
                        const SizedBox(width: 4),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                          decoration: BoxDecoration(
                            color: p.danger,
                            borderRadius: BorderRadius.circular(999),
                          ),
                          child: Text(
                            toPersianDigits(otherUnread),
                            style: const TextStyle(
                              color: Colors.white,
                              fontSize: 9.5,
                              fontWeight: FontWeight.w800,
                            ),
                          ),
                        ),
                      ],
                      const SizedBox(width: 2),
                      Icon(Icons.keyboard_arrow_down_rounded, size: 16, color: p.textMuted),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 4),
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: _showSearch ? Icons.close_rounded : Icons.search_rounded,
                tooltip: 'جستجو در چت',
                size: 36,
                active: _showSearch,
                onTap: () {
                  setState(() {
                    _showSearch = !_showSearch;
                    if (!_showSearch) {
                      _searchCtrl.clear();
                      c.setChatSearch('');
                    }
                  });
                },
              ),
              if (!c.hasAnyVadanaLogin) ...[
                const SizedBox(width: 4),
                VadanaLoginButton(controller: c, palette: p),
              ],
            ],
          ),
        ),

        // 1.5 One-Tap Labeled Quick Action Bar (Bot, Slides, Class Voice, Connection/Timer, Old Chats)
        SizedBox(
          height: 44,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 6),
            children: [
              _QuickActionPill(
                key: const Key('live_chat_quick_bot_pill'),
                palette: p,
                icon: botActive ? Icons.smart_toy_rounded : Icons.smart_toy_outlined,
                label: botActive ? 'ربات: فعال' : 'ربات چت',
                active: botActive,
                showDot: botActive,
                dotColor: p.accent,
                onTap: () => showQuickBotSheet(
                  context,
                  controller: c,
                  palette: p,
                  onOpenConnectionTab: widget.onOpenConnection,
                ),
              ),
              const SizedBox(width: 8),
              _QuickActionPill(
                key: const Key('live_chat_hand_pill'),
                palette: p,
                icon: (rt.isConnected && ms.handRaised)
                    ? Icons.back_hand_rounded
                    : Icons.back_hand_outlined,
                label: (rt.isConnected && ms.handRaised) ? 'دست بالا' : 'اجازه صحبت',
                active: rt.isConnected && ms.handRaised,
                showDot: rt.isConnected && ms.handRaised,
                dotColor: p.warn,
                onTap: () {
                  if (!rt.isConnected) {
                    showActionToast(
                      context,
                      p,
                      'ابتدا به یک کلاس متصل شوید تا درخواست اجازه صحبت ارسال شود',
                      isSuccess: false,
                    );
                    return;
                  }
                  final wasUp = ms.handRaised;
                  final ok = c.toggleHandRaised(rt.config.id);
                  if (ok) {
                    showActionToast(
                      context,
                      p,
                      wasUp
                          ? 'دست شما پایین آورده شد'
                          : 'درخواست اجازه صحبت (دست بالا) ارسال شد',
                      isSuccess: !wasUp,
                    );
                  }
                },
              ),
              const SizedBox(width: 8),
              _QuickActionPill(
                key: const Key('live_chat_mic_pill'),
                palette: p,
                icon: !rt.isConnected
                    ? Icons.mic_none_rounded
                    : (ms.micConnected
                        ? (ms.micMuted ? Icons.mic_off_rounded : Icons.mic_rounded)
                        : (ms.hasMicRights ? Icons.mic_none_rounded : Icons.mic_off_outlined)),
                label: !rt.isConnected
                    ? 'میکروفون'
                    : (ms.micConnected
                        ? (ms.micMuted ? 'میکروفون بسته' : 'در حال صحبت')
                        : (ms.micConnecting
                            ? 'اتصال میکروفون...'
                            : (ms.hasMicRights ? 'شروع صحبت' : 'میکروفون'))),
                active: rt.isConnected && ((ms.micConnected && !ms.micMuted) || ms.hasMicRights),
                danger: rt.isConnected && ms.micConnected && ms.micMuted,
                showDot: rt.isConnected && ms.micConnected && !ms.micMuted,
                dotColor: p.success,
                onTap: () async {
                  if (!rt.isConnected) {
                    showClassVoiceControlSheet(context, controller: c, palette: p);
                    return;
                  }
                  if (ms.micConnected) {
                    final wasMuted = ms.micMuted;
                    c.toggleClassMicMute(rt.config.id);
                    showActionToast(
                      context,
                      p,
                      wasMuted ? 'میکروفون شما وصل شد 🎙' : 'میکروفون شما بی‌صدا شد 🔇',
                      isSuccess: wasMuted,
                    );
                  } else if (ms.hasMicRights) {
                    final err = await c.connectClassMic(rt.config.id);
                    if (context.mounted) {
                      showActionToast(
                        context,
                        p,
                        err ?? 'در حال اتصال میکروفون به کلاس...',
                        isSuccess: err == null,
                      );
                    }
                  } else {
                    showClassVoiceControlSheet(context, controller: c, palette: p);
                  }
                },
                onLongPress: () => showClassVoiceControlSheet(context, controller: c, palette: p),
              ),
              const SizedBox(width: 8),
              _QuickActionPill(
                key: const Key('live_chat_quick_slides_pill'),
                palette: p,
                icon: Icons.photo_library_outlined,
                label: rt.sharedImages.isNotEmpty
                    ? 'اسلایدها (${toPersianDigits(rt.sharedImages.length)})'
                    : 'اسلایدها',
                active: rt.sharedImages.isNotEmpty || rt.unreadSharedCount > 0,
                showDot: rt.unreadSharedCount > 0,
                dotColor: p.accent,
                onTap: widget.onOpenClassMedia,
              ),
              const SizedBox(width: 8),
              _QuickActionPill(
                key: const Key('live_chat_quick_voice_pill'),
                palette: p,
                icon: c.settings.voiceEnabled
                    ? (speakingNow ? Icons.graphic_eq_rounded : Icons.volume_up_rounded)
                    : Icons.volume_off_rounded,
                label: c.settings.voiceEnabled ? 'صدای کلاس' : 'صدا: بی‌صدا',
                active: voiceLive && speakingNow,
                danger: !c.settings.voiceEnabled,
                showDot: voiceLive,
                dotColor: p.success,
                onTap: () => showClassVoiceControlSheet(context, controller: c, palette: p),
                onLongPress: () {
                  final next = !c.settings.voiceEnabled;
                  c.setClassVoiceEnabled(next);
                  showActionToast(
                    context,
                    p,
                    next ? 'صدای زنده کلاس روشن شد' : 'صدای زنده کلاس بی‌صدا شد',
                    isSuccess: next,
                  );
                },
              ),
              const SizedBox(width: 8),
              _QuickActionPill(
                key: const Key('live_chat_quick_connect_pill'),
                palette: p,
                icon: rt.timerDeadline != null ? Icons.timer_rounded : Icons.link_rounded,
                label: rt.timerDeadline != null ? 'تایمر فعال' : 'اتصال و تایمر',
                active: rt.timerDeadline != null,
                showDot: rt.timerDeadline != null,
                dotColor: p.accent,
                onTap: widget.onOpenConnection,
              ),
              const SizedBox(width: 8),
              _QuickActionPill(
                key: const Key('live_chat_quick_history_pill'),
                palette: p,
                icon: Icons.history_rounded,
                label: 'چت‌های قدیمی',
                active: false,
                onTap: () => _showOldChatsSheet(c, p),
              ),
            ],
          ),
        ),

        // 2. ONE Unified Live Voice & Active Slide Preview Strip (only when connected/live)
        ChatClassMediaStrip(
          controller: c,
          palette: p,
          onOpenFullMedia: widget.onOpenClassMedia,
        ),

        // 2.5 Live Auto-Join Status Alert Strip (2-row layout, never clips text!)
        if (rt.config.automationEnabled &&
            (rt.autoJoinPhase == 'attempting' ||
                rt.autoJoinPhase == 'not_open' ||
                rt.autoJoinPhase == 'failed'))
          _LiveAutoJoinBanner(
            runtime: rt,
            palette: p,
            onRetry: () => c.retryActiveAutoJoinNow(rt.config.id),
            onOpenAutomation: () => c.selectTab(2),
          ),

        // 3. Whisper-Quiet Text-Only Filter Tabs with Solar Gold Underline
        Container(
          height: 38,
          decoration: BoxDecoration(
            border: Border(bottom: BorderSide(color: p.hairline)),
          ),
          child: Row(
            children: [
              Expanded(
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  children: [
                    _MinimalFilterTab(
                      palette: p,
                      label: 'همه',
                      selected: c.chatFilter == 'all',
                      onTap: () => c.setChatFilter('all'),
                    ),
                    const SizedBox(width: 20),
                    _MinimalFilterTab(
                      palette: p,
                      label: 'همگانی',
                      selected: c.chatFilter == 'public',
                      onTap: () => c.setChatFilter('public'),
                    ),
                    const SizedBox(width: 20),
                    _MinimalFilterTab(
                      palette: p,
                      label: 'خصوصی',
                      selected: c.chatFilter == 'private',
                      onTap: () => c.setChatFilter('private'),
                    ),
                    const SizedBox(width: 20),
                    _MinimalFilterTab(
                      palette: p,
                      label: 'ارائه‌دهندگان',
                      selected: c.chatFilter == 'presenters',
                      onTap: () => c.setChatFilter('presenters'),
                    ),
                  ],
                ),
              ),
              if (rt.messages.isNotEmpty)
                FrostedIconButton(
                  palette: p,
                  bare: true,
                  icon: Icons.delete_sweep_outlined,
                  tooltip: 'پاک کردن نمایش صفحه (تاریخچه حفظ می‌شود)',
                  size: 36,
                  onTap: () => c.clearChatFeed(rt.config.id),
                ),
              const SizedBox(width: 8),
            ],
          ),
        ),

        if (_showSearch)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 4),
            child: TextField(
              controller: _searchCtrl,
              autofocus: true,
              onChanged: c.setChatSearch,
              decoration: const InputDecoration(
                hintText: 'جستجو در متن پیام یا نام فرستنده...',
                prefixIcon: Icon(Icons.search_rounded, size: 19),
                isDense: true,
              ),
            ),
          ),

        // 4. Airy Borderless Messages Stream (bottom-anchored with reverse: true so
        // returning from any other tab ALWAYS starts at the newest messages at the bottom!)
        Expanded(
          child: messages.isEmpty
              ? _EmptyChatHero(
                  palette: p,
                  isConnected: rt.isConnected,
                  accountLabel: rt.config.label,
                  onOpenConnection: widget.onOpenConnection,
                  onOpenAutomation: () => c.selectTab(2),
                  onOpenSite: () => c.platform.openUrl(developerSiteUrl),
                )
              : Stack(
                  children: [
                    ListView.builder(
                      controller: _scrollCtrl,
                      reverse: true,
                      padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
                      itemCount: messages.length,
                      itemBuilder: (ctx, i) {
                        final m = messages[messages.length - 1 - i];
                        if (m.isSessionDivider) {
                          return _SessionDividerPill(
                            key: ValueKey('${m.id}_$i'),
                            message: m,
                            palette: p,
                          );
                        }
                        if (m.isAutoBot) {
                          return _AutoBotInlinePill(
                            key: ValueKey('${m.id}_$i'),
                            message: m,
                            palette: p,
                          );
                        }
                        final senderColor =
                            _senderColors[m.sender.hashCode.abs() % _senderColors.length];
                        return _ChatBubble(
                          key: ValueKey('${m.id}_$i'),
                          message: m,
                          palette: p,
                          senderColor: senderColor,
                        );
                      },
                    ),
                    if (_showScrollToBottom)
                      Positioned(
                        bottom: 12,
                        left: 16,
                        child: Material(
                          color: p.accent,
                          borderRadius: BorderRadius.circular(999),
                          elevation: 4,
                          child: InkWell(
                            borderRadius: BorderRadius.circular(999),
                            onTap: () {
                              HapticFeedback.selectionClick();
                              _scrollToBottom(animate: true);
                            },
                            child: Padding(
                              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Icon(Icons.arrow_downward_rounded, size: 15, color: p.onAccent),
                                  const SizedBox(width: 4),
                                  Text(
                                    'آخرین پیام‌ها',
                                    style: TextStyle(
                                      color: p.onAccent,
                                      fontSize: 11.5,
                                      fontWeight: FontWeight.w800,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
        ),

        // Quick Replies Strip
        if (_showEmoji)
          SizedBox(
            height: 42,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: 16),
              itemCount: _quickReplies.length,
              separatorBuilder: (_, _) => const SizedBox(width: 7),
              itemBuilder: (ctx, i) => GestureDetector(
                onTap: () {
                  HapticFeedback.selectionClick();
                  final item = _quickReplies[i];
                  final cur = _msgCtrl.text;
                  _msgCtrl.text = cur.isEmpty ? item : '$cur $item';
                  _msgCtrl.selection = TextSelection.collapsed(offset: _msgCtrl.text.length);
                },
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 13),
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: p.cardBg,
                    borderRadius: BorderRadius.circular(999),
                    border: Border.all(color: p.cardBorder),
                  ),
                  child: Text(
                    _quickReplies[i],
                    style: TextStyle(color: p.textPrimary, fontSize: 12),
                  ),
                ),
              ),
            ),
          ),

        // 5. Sleek Floating Pill Composer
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
                    border: Border.all(color: p.cardBorder, width: 0.85),
                  ),
                  padding: const EdgeInsets.symmetric(horizontal: 6),
                  child: Row(
                    children: [
                      IconButton(
                        tooltip: 'پیام‌های آماده و ایموجی',
                        onPressed: () {
                          HapticFeedback.selectionClick();
                          setState(() => _showEmoji = !_showEmoji);
                        },
                        icon: Icon(
                          _showEmoji
                              ? Icons.keyboard_alt_outlined
                              : Icons.sentiment_satisfied_alt_rounded,
                          color: _showEmoji ? p.accent : p.textMuted,
                          size: 21,
                        ),
                      ),
                      Expanded(
                        child: TextField(
                          controller: _msgCtrl,
                          minLines: 1,
                          maxLines: 3,
                          textInputAction: TextInputAction.send,
                          onSubmitted: (_) => _send(),
                          decoration: InputDecoration(
                            hintText: rt.isConnected
                                ? 'پیام به چت همگانی...'
                                : 'ابتدا به کلاس متصل شوید...',
                            filled: false,
                            border: InputBorder.none,
                            enabledBorder: InputBorder.none,
                            focusedBorder: InputBorder.none,
                            contentPadding: const EdgeInsets.symmetric(vertical: 11),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Opacity(
                opacity: rt.isConnected ? 1.0 : 0.42,
                child: Container(
                  width: 44,
                  height: 44,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: p.accent,
                  ),
                  child: Material(
                    color: Colors.transparent,
                    child: InkWell(
                      customBorder: const CircleBorder(),
                      onTap: rt.isConnected ? _send : null,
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

class _MinimalFilterTab extends StatelessWidget {
  const _MinimalFilterTab({
    required this.palette,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final AppPalette palette;
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          const Spacer(),
          Text(
            label,
            style: TextStyle(
              color: selected ? palette.textPrimary : palette.textMuted,
              fontSize: 13,
              fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
            ),
          ),
          const Spacer(),
          AnimatedContainer(
            duration: const Duration(milliseconds: 170),
            height: 2.2,
            width: selected ? 30 : 0,
            decoration: BoxDecoration(
              color: palette.accent,
              borderRadius: BorderRadius.circular(999),
            ),
          ),
        ],
      ),
    );
  }
}

class _SessionDividerPill extends StatelessWidget {
  const _SessionDividerPill({
    super.key,
    required this.message,
    required this.palette,
  });

  final ChatMessage message;
  final AppPalette palette;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 12),
      child: Row(
        children: [
          Expanded(child: Divider(height: 1, color: palette.hairline)),
          Container(
            margin: const EdgeInsets.symmetric(horizontal: 10),
            padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 4),
            decoration: BoxDecoration(
              color: palette.inputBg,
              borderRadius: BorderRadius.circular(999),
              border: Border.all(color: palette.cardBorder),
            ),
            child: Text(
              message.text,
              style: TextStyle(
                color: palette.textSecondary,
                fontSize: 11,
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
          Expanded(child: Divider(height: 1, color: palette.hairline)),
        ],
      ),
    );
  }
}

class _QuickActionPill extends StatelessWidget {
  const _QuickActionPill({
    super.key,
    required this.palette,
    required this.icon,
    required this.label,
    required this.onTap,
    this.onLongPress,
    this.active = false,
    this.danger = false,
    this.showDot = false,
    this.dotColor,
  });

  final AppPalette palette;
  final IconData icon;
  final String label;
  final VoidCallback onTap;
  final VoidCallback? onLongPress;
  final bool active;
  final bool danger;
  final bool showDot;
  final Color? dotColor;

  @override
  Widget build(BuildContext context) {
    final bg = danger
        ? palette.dangerBg
        : (active ? palette.accentBg : palette.cardBg);
    final bd = danger
        ? palette.dangerBorder
        : (active ? palette.accentBorder : palette.cardBorder);
    final fg = danger
        ? palette.danger
        : (active ? palette.accentSoft : palette.textPrimary);
    final iconCol = danger
        ? palette.danger
        : (active ? palette.accent : palette.textSecondary);

    return Material(
      color: bg,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(999),
        side: BorderSide(color: bd, width: active ? 1.05 : 0.85),
      ),
      child: InkWell(
        borderRadius: BorderRadius.circular(999),
        onTap: () {
          HapticFeedback.selectionClick();
          onTap();
        },
        onLongPress: onLongPress == null
            ? null
            : () {
                HapticFeedback.mediumImpact();
                onLongPress!();
              },
        child: Container(
          height: 36,
          padding: const EdgeInsets.symmetric(horizontal: 11),
          alignment: Alignment.center,
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (showDot) ...[
                Container(
                  width: 6,
                  height: 6,
                  decoration: BoxDecoration(
                    color: dotColor ?? palette.accent,
                    shape: BoxShape.circle,
                  ),
                ),
                const SizedBox(width: 6),
              ],
              Icon(icon, size: 15, color: iconCol),
              const SizedBox(width: 6),
              Text(
                label,
                maxLines: 1,
                style: TextStyle(
                  color: fg,
                  fontSize: 12,
                  fontWeight: active ? FontWeight.w800 : FontWeight.w600,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _LiveAutoJoinBanner extends StatelessWidget {
  const _LiveAutoJoinBanner({
    required this.runtime,
    required this.palette,
    required this.onRetry,
    required this.onOpenAutomation,
  });

  final AccountRuntime runtime;
  final AppPalette palette;
  final VoidCallback onRetry;
  final VoidCallback onOpenAutomation;

  @override
  Widget build(BuildContext context) {
    final isFailed = runtime.autoJoinPhase == 'failed';
    final isNotOpen = runtime.autoJoinPhase == 'not_open';
    final fg = isFailed ? palette.danger : (isNotOpen ? palette.warn : palette.accent);
    final bg = isFailed ? palette.dangerBg : (isNotOpen ? palette.warnBg : palette.accentBg);
    final brd =
        isFailed ? palette.dangerBorder : (isNotOpen ? palette.warnBorder : palette.accentBorder);
    final retryRem = runtime.autoJoinNextRetryAt != null
        ? runtime.autoJoinNextRetryAt!.difference(DateTime.now()).inSeconds.clamp(0, 999)
        : 0;
    final retryTxt = retryRem > 0 ? ' • تلاش بعدی تا ${toPersianDigits(retryRem)}ث' : '';

    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      child: Container(
        padding: const EdgeInsets.fromLTRB(12, 9, 12, 9),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(13),
          border: Border.all(color: brd),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Padding(
                  padding: const EdgeInsets.only(top: 1),
                  child: Icon(
                    isFailed
                        ? Icons.error_outline_rounded
                        : (isNotOpen ? Icons.hourglass_top_rounded : Icons.bolt_rounded),
                    size: 17,
                    color: fg,
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    '${runtime.autoJoinMessage}$retryTxt',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      color: fg,
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      height: 1.45,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                GlassPillButton(
                  palette: palette,
                  height: 30,
                  radius: 9,
                  icon: Icons.refresh_rounded,
                  label: 'تلاش مجدد',
                  onPressed: onRetry,
                ),
                const SizedBox(width: 8),
                GlassPillButton(
                  palette: palette,
                  height: 30,
                  radius: 9,
                  icon: Icons.open_in_new_rounded,
                  label: 'کلاس‌ها',
                  onPressed: onOpenAutomation,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _AutoBotInlinePill extends StatelessWidget {
  const _AutoBotInlinePill({
    super.key,
    required this.message,
    required this.palette,
  });

  final ChatMessage message;
  final AppPalette palette;

  @override
  Widget build(BuildContext context) {
    final shortTime =
        message.whenStr.length >= 5 ? message.whenStr.substring(0, 5) : message.whenStr;
    return Center(
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 10),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
        decoration: BoxDecoration(
          color: palette.cardBg,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: palette.cardBorder),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.repeat_rounded, size: 15, color: palette.accent),
            const SizedBox(width: 7),
            Flexible(
              child: Text(
                'ربات تکرار • ${message.text}',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: palette.textSecondary,
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            const SizedBox(width: 8),
            Text(
              toPersianDigits(shortTime),
              style: TextStyle(color: palette.textMuted, fontSize: 10.5),
            ),
          ],
        ),
      ),
    );
  }
}

class _ChatBubble extends StatelessWidget {
  const _ChatBubble({
    super.key,
    required this.message,
    required this.palette,
    required this.senderColor,
  });

  final ChatMessage message;
  final AppPalette palette;
  final Color senderColor;

  @override
  Widget build(BuildContext context) {
    final isMe = message.isMe;
    final isPrivate = message.type == 2;
    final bg = isMe
        ? palette.bubbleOutgoing
        : (isPrivate ? palette.warnBg : palette.bubbleIncoming);
    final shortTime =
        message.whenStr.length >= 5 ? message.whenStr.substring(0, 5) : message.whenStr;

    return Align(
      alignment: isMe ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 5),
        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.80),
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 9),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadiusDirectional.only(
            topStart: const Radius.circular(18),
            topEnd: const Radius.circular(18),
            bottomStart: Radius.circular(isMe ? 18 : 6),
            bottomEnd: Radius.circular(isMe ? 6 : 18),
          ),
          border: Border.all(
            color: isPrivate
                ? palette.warnBorder
                : (isMe ? palette.accentBorder.withValues(alpha: 0.28) : palette.cardBorder),
            width: 0.85,
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (!isMe) ...[
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Flexible(
                    child: Text(
                      message.sender,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        color: senderColor,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  if (message.type != 0) ...[
                    const SizedBox(width: 6),
                    StatusPill(
                      label: message.recipient.isNotEmpty
                          ? '${message.label} ← ${message.recipient}'
                          : message.label,
                      color: palette.warn,
                      bgColor: palette.warnBg,
                      compact: true,
                    ),
                  ],
                ],
              ),
              const SizedBox(height: 4),
            ],
            SelectableText(
              message.text,
              textDirection: isMostlyLtr(message.text) ? TextDirection.ltr : TextDirection.rtl,
              style: TextStyle(
                color: palette.textPrimary,
                fontSize: 14,
                height: 1.5,
              ),
            ),
            const SizedBox(height: 5),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (isMe) ...[
                  Icon(Icons.done_all_rounded, size: 14, color: palette.accent),
                  const SizedBox(width: 4),
                ],
                Text(
                  toPersianDigits(shortTime),
                  style: TextStyle(color: palette.textMuted, fontSize: 10.5),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _EmptyChatHero extends StatelessWidget {
  const _EmptyChatHero({
    required this.palette,
    required this.isConnected,
    required this.accountLabel,
    required this.onOpenConnection,
    required this.onOpenAutomation,
    required this.onOpenSite,
  });

  final AppPalette palette;
  final bool isConnected;
  final String accountLabel;
  final VoidCallback onOpenConnection;
  final VoidCallback onOpenAutomation;
  final VoidCallback onOpenSite;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: GlassCard(
          palette: palette,
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 56,
                height: 56,
                decoration: BoxDecoration(
                  color: palette.accentBg,
                  shape: BoxShape.circle,
                ),
                child: Icon(
                  isConnected ? Icons.mark_chat_read_rounded : Icons.forum_outlined,
                  size: 26,
                  color: palette.accent,
                ),
              ),
              const SizedBox(height: 14),
              Text(
                isConnected
                    ? 'متصل به کلاس — منتظر پیام جدید'
                    : 'آماده اتصال برای «$accountLabel»',
                textAlign: TextAlign.center,
                style: TextStyle(
                  color: palette.textPrimary,
                  fontSize: 15,
                  fontWeight: FontWeight.w800,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                isConnected
                    ? 'پیام‌های جدید کلاس لحظه‌ای نمایش داده می‌شوند و ربات در صورت فعال بودن خودکار پاسخ می‌دهد.'
                    : 'لینک اتاق را وارد کنید یا اتوماسیون کلاس‌های وادانا را روشن کنید تا سر وقت وارد کلاس شوید.',
                textAlign: TextAlign.center,
                style: TextStyle(color: palette.textSecondary, fontSize: 12.5, height: 1.55),
              ),
              if (!isConnected) ...[
                const SizedBox(height: 18),
                PrimaryGlowButton(
                  palette: palette,
                  height: 44,
                  label: 'اتصال به اتاق و تنظیم تایمر',
                  icon: Icons.bolt_rounded,
                  onPressed: onOpenConnection,
                ),
                const SizedBox(height: 10),
                GlassPillButton(
                  palette: palette,
                  label: 'ورود خودکار از اتوماسیون کلاس‌ها',
                  icon: Icons.ondemand_video_rounded,
                  expand: true,
                  radius: 14,
                  onPressed: onOpenAutomation,
                ),
              ],
              const SizedBox(height: 12),
              DeveloperSiteFooter(
                palette: palette,
                compact: true,
                onTap: onOpenSite,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
