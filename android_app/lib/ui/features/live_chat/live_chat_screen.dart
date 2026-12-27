import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/utils/persian_utils.dart';
import '../../../domain/models/app_models.dart';
import '../../core/app_controller.dart';
import '../../core/theme/app_theme.dart';
import '../../core/widgets/glass_widgets.dart';

class LiveChatScreen extends StatefulWidget {
  const LiveChatScreen({
    super.key,
    required this.controller,
    required this.palette,
    required this.onOpenGeminiQuick,
    required this.onOpenConnection,
  });

  final AppController controller;
  final AppPalette palette;
  final VoidCallback onOpenGeminiQuick;
  final VoidCallback onOpenConnection;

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
    Color(0xFF38BDF8),
    Color(0xFFFB923C),
    Color(0xFFA78BFA),
    Color(0xFF34D399),
    Color(0xFFF472B6),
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
        const SnackBar(content: Text('ابتدا از دکمه کنترل اتصال به کلاس متصل شوید.')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.controller;
    final p = widget.palette;
    final rt = c.activeRuntime;
    final messages = c.filteredActiveMessages();

    return Column(
      children: [
        // 1. Sleek Floating Header Card (exact match to Nano Banana Screen 1)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
          child: GlassCard(
            palette: p,
            radius: 22,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            child: Row(
              children: [
                BrandLogoBadge(palette: p, size: 42),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        appNameFa,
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
                          Expanded(
                            child: Text(
                              rt.isConnected
                                  ? '${rt.roomTitle.isNotEmpty ? rt.roomTitle : 'کلاس فعال'} • متصل'
                                  : rt.connStatusText,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: rt.isConnected ? p.textSecondary : p.textMuted,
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
                const SizedBox(width: 8),
                // Golden Gemini Quick Trigger Pill
                PrimaryGlowButton(
                  palette: p,
                  label: 'جمنای',
                  icon: Icons.auto_awesome_rounded,
                  fullWidth: false,
                  height: 38,
                  radius: 999,
                  onPressed: widget.onOpenGeminiQuick,
                ),
                const SizedBox(width: 8),
                FrostedIconButton(
                  palette: p,
                  icon: Icons.tune_rounded,
                  tooltip: 'اتصال، تایمر و تنظیمات ربات',
                  size: 40,
                  active: c.anyTimerActive || rt.config.autoRepeat,
                  badgeDot: c.anyTimerActive,
                  onTap: widget.onOpenConnection,
                ),
              ],
            ),
          ),
        ),

        // 2. Multi-Account Floating Pills (directly on dark canvas, zero heavy box)
        AccountSwitcherBar(controller: c, palette: p),
        const SizedBox(height: 10),

        // 3. Slim Filter & Stats Strip
        SizedBox(
          height: 36,
          child: ListView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 16),
            children: [
              _FilterPill(
                palette: p,
                label: 'همه',
                selected: c.chatFilter == 'all',
                onTap: () => c.setChatFilter('all'),
              ),
              const SizedBox(width: 7),
              _FilterPill(
                palette: p,
                label: 'همگانی',
                selected: c.chatFilter == 'public',
                onTap: () => c.setChatFilter('public'),
              ),
              const SizedBox(width: 7),
              _FilterPill(
                palette: p,
                label: 'خصوصی',
                selected: c.chatFilter == 'private',
                onTap: () => c.setChatFilter('private'),
              ),
              const SizedBox(width: 7),
              _FilterPill(
                palette: p,
                label: 'ارائه‌دهندگان',
                selected: c.chatFilter == 'presenters',
                onTap: () => c.setChatFilter('presenters'),
              ),
              const SizedBox(width: 7),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 11),
                alignment: Alignment.center,
                decoration: BoxDecoration(
                  color: p.cardSubtle,
                  borderRadius: BorderRadius.circular(999),
                  border: Border.all(color: p.cardBorder),
                ),
                child: Text(
                  '${toPersianDigits(rt.onlineUsers)} کاربر • ${toPersianDigits(messages.length)} پیام',
                  style: TextStyle(color: p.textMuted, fontSize: 11.5, fontWeight: FontWeight.w600),
                ),
              ),
              const SizedBox(width: 7),
              FrostedIconButton(
                palette: p,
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
              if (rt.messages.isNotEmpty) ...[
                const SizedBox(width: 6),
                FrostedIconButton(
                  palette: p,
                  icon: Icons.delete_sweep_rounded,
                  tooltip: 'پاک کردن نمایش چت',
                  size: 36,
                  onTap: () => c.clearChatFeed(rt.config.id),
                ),
              ],
            ],
          ),
        ),

        if (_showSearch)
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 10, 16, 2),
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

        const SizedBox(height: 8),

        // 4. Clean Spacious Messages Stream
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
                  padding: const EdgeInsets.fromLTRB(16, 6, 16, 14),
                  itemCount: messages.length,
                  itemBuilder: (ctx, i) {
                    final m = messages[i];
                    if (m.isAutoBot) {
                      return _AutoBotInlinePill(key: ValueKey(m.id), message: m, palette: p);
                    }
                    final senderColor = _senderColors[m.sender.hashCode.abs() % _senderColors.length];
                    return _ChatBubble(
                      key: ValueKey(m.id),
                      message: m,
                      palette: p,
                      senderColor: senderColor,
                    );
                  },
                ),
        ),

        // Quick Replies Drawer
        if (_showEmoji)
          SizedBox(
            height: 44,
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

        // 5. Sleek Pill Composer (exact match to Nano Banana Screen 1)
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
                  padding: const EdgeInsets.symmetric(horizontal: 8),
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
                          size: 22,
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
              // Glowing Circular Golden Send Button
              Opacity(
                opacity: rt.isConnected ? 1.0 : 0.45,
                child: Container(
                  width: 48,
                  height: 48,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    gradient: LinearGradient(colors: [p.accent, p.accentDeep]),
                    boxShadow: rt.isConnected
                        ? [BoxShadow(color: p.accentGlow, blurRadius: 14, offset: const Offset(0, 3))]
                        : null,
                  ),
                  child: Material(
                    color: Colors.transparent,
                    child: InkWell(
                      customBorder: const CircleBorder(),
                      onTap: rt.isConnected ? _send : null,
                      child: Icon(Icons.send_rounded, color: p.onAccent, size: 21),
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

class _FilterPill extends StatelessWidget {
  const _FilterPill({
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
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 160),
        padding: const EdgeInsets.symmetric(horizontal: 14),
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: selected ? palette.accent : palette.cardSubtle,
          borderRadius: BorderRadius.circular(999),
          border: Border.all(color: selected ? palette.accent : palette.cardBorder),
        ),
        child: Text(
          label,
          style: TextStyle(
            color: selected ? palette.onAccent : palette.textSecondary,
            fontSize: 12,
            fontWeight: selected ? FontWeight.w800 : FontWeight.w600,
          ),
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
    return Center(
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 8),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        decoration: BoxDecoration(
          color: palette.accentBg,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: palette.accentBorder),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.repeat_rounded, size: 16, color: palette.accent),
            const SizedBox(width: 7),
            Flexible(
              child: Text(
                '${message.sender} • ${message.text}  ${toPersianDigits(message.whenStr.substring(0, 5))}',
                style: TextStyle(
                  color: palette.accentSoft,
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              ),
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
        ? palette.accentBg
        : (isPrivate ? palette.warnBg : palette.cardBg);
    final bd = isMe
        ? palette.accentBorder.withValues(alpha: 0.65)
        : (isPrivate ? palette.warnBorder : palette.cardBorder);
    final shortTime = message.whenStr.length >= 5
        ? message.whenStr.substring(0, 5)
        : message.whenStr;

    return Align(
      alignment: isMe ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 5),
        constraints: BoxConstraints(maxWidth: MediaQuery.sizeOf(context).width * 0.82),
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 9),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadiusDirectional.only(
            topStart: const Radius.circular(18),
            topEnd: const Radius.circular(18),
            bottomStart: Radius.circular(isMe ? 18 : 6),
            bottomEnd: Radius.circular(isMe ? 6 : 18),
          ),
          border: Border.all(color: bd),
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
                        fontSize: 12.5,
                        fontWeight: FontWeight.w800,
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
                Text(
                  toPersianDigits(shortTime),
                  style: TextStyle(color: palette.textMuted, fontSize: 10.5),
                ),
                if (isMe) ...[
                  const SizedBox(width: 4),
                  Icon(Icons.done_all_rounded, size: 14, color: palette.accent),
                ],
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
                width: 64,
                height: 64,
                decoration: BoxDecoration(
                  color: palette.accentBg,
                  shape: BoxShape.circle,
                  border: Border.all(color: palette.accentBorder),
                ),
                child: Icon(
                  isConnected ? Icons.mark_chat_read_rounded : Icons.forum_rounded,
                  size: 30,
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
                  fontSize: 15.5,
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
                  height: 46,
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
