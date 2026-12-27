import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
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
      Future<void>.delayed(const Duration(milliseconds: 100), () {
        if (_scrollCtrl.hasClients) {
          _scrollCtrl.animateTo(
            _scrollCtrl.position.maxScrollExtent,
            duration: const Duration(milliseconds: 220),
            curve: Curves.easeOut,
          );
        }
      });
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('ابتدا از آیکون تنظیمات اتصال به کلاس متصل شوید.')),
      );
    }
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
        ? 'متصل • ${toPersianDigits(rt.onlineUsers)} کاربر • ${rt.config.label}'
        : '${rt.connStatusText} • ${rt.config.label}';

    return Column(
      children: [
        // 1. Borderless Minimalist Top Bar
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 8),
          child: Row(
            children: [
              BrandLogoBadge(palette: p, size: 32),
              const SizedBox(width: 10),
              Expanded(
                child: GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTap: () => showAccountSwitcherSheet(context, controller: c, palette: p),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        rt.roomTitle.isNotEmpty ? rt.roomTitle : appNameFa,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: p.textPrimary,
                          fontSize: 16.5,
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
                                fontWeight: FontWeight.w500,
                              ),
                            ),
                          ),
                          const SizedBox(width: 2),
                          Icon(
                            Icons.keyboard_arrow_down_rounded,
                            size: 15,
                            color: p.textMuted,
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
                        ],
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 6),
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.photo_library_outlined,
                tooltip: 'تصاویر و اسلایدهای کلاس',
                size: 36,
                active: rt.sharedImages.isNotEmpty,
                badgeDot: rt.unreadSharedCount > 0 || rt.sharedImages.isNotEmpty,
                badgeColor: p.accent,
                onTap: widget.onOpenClassMedia,
              ),
              FrostedIconButton(
                palette: p,
                bare: true,
                icon: Icons.tune_rounded,
                tooltip: 'اتصال، تایمر و تنظیمات ربات',
                size: 36,
                active: c.anyTimerActive || rt.config.autoRepeat,
                badgeDot: c.anyTimerActive,
                badgeColor: p.accent,
                onTap: widget.onOpenConnection,
              ),
              if (!c.hasAnyVadanaLogin) ...[
                const SizedBox(width: 4),
                VadanaLoginButton(controller: c, palette: p),
              ],
            ],
          ),
        ),

        // 2. ONE Unified Live Voice & Active Slide Pill Strip
        ChatClassMediaStrip(
          controller: c,
          palette: p,
          onOpenFullMedia: widget.onOpenClassMedia,
        ),

        // 3. Whisper-Quiet Text-Only Filter Tabs with Solar Gold Underline
        Container(
          height: 40,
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
              if (rt.messages.isNotEmpty)
                FrostedIconButton(
                  palette: p,
                  bare: true,
                  icon: Icons.delete_sweep_outlined,
                  tooltip: 'پاک کردن نمایش چت',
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

        // 4. Airy Borderless Messages Stream
        Expanded(
          child: messages.isEmpty
              ? _EmptyChatHero(
                  palette: p,
                  isConnected: rt.isConnected,
                  accountLabel: rt.config.label,
                  onOpenConnection: widget.onOpenConnection,
                  onOpenAutomation: () => c.selectTab(2),
                )
              : ListView.builder(
                  controller: _scrollCtrl,
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
                  itemCount: messages.length,
                  itemBuilder: (ctx, i) {
                    final m = messages[i];
                    if (m.isAutoBot) {
                      return _AutoBotInlinePill(key: ValueKey(m.id), message: m, palette: p);
                    }
                    final senderColor =
                        _senderColors[m.sender.hashCode.abs() % _senderColors.length];
                    return _ChatBubble(
                      key: ValueKey(m.id),
                      message: m,
                      palette: p,
                      senderColor: senderColor,
                    );
                  },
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
  });

  final AppPalette palette;
  final bool isConnected;
  final String accountLabel;
  final VoidCallback onOpenConnection;
  final VoidCallback onOpenAutomation;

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
            ],
          ),
        ),
      ),
    );
  }
}
