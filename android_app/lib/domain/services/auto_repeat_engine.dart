import '../../core/utils/persian_utils.dart';

/// Tracks repeated public chat messages inside a sliding window with a global cooldown.
/// Exact behavioral port of Python `RepeatDetector` in chat_watcher.py.
class RepeatDetector {
  RepeatDetector({
    this.enabled = false,
    int threshold = 3,
    double windowSeconds = 60.0,
    double cooldownSeconds = 120.0,
    this.distinctUsers = true,
  })  : threshold = threshold < 2 ? 2 : threshold,
        windowSeconds = windowSeconds < 5.0 ? 5.0 : windowSeconds,
        cooldownSeconds = cooldownSeconds < 0.0 ? 0.0 : cooldownSeconds;

  bool enabled;
  int threshold;
  double windowSeconds;
  double cooldownSeconds;
  bool distinctUsers;

  final Map<String, List<({double ts, String sender})>> _hits = {};
  double? _lastSentAt;

  void configure({
    required bool enabled,
    required int threshold,
    required double windowSeconds,
    required double cooldownSeconds,
    required bool distinctUsers,
  }) {
    this.enabled = enabled;
    this.threshold = threshold < 2 ? 2 : threshold;
    this.windowSeconds = windowSeconds < 5.0 ? 5.0 : windowSeconds;
    this.cooldownSeconds = cooldownSeconds < 0.0 ? 0.0 : cooldownSeconds;
    this.distinctUsers = distinctUsers;
  }

  void reset() {
    _hits.clear();
    _lastSentAt = null;
  }

  /// Record a live public message. Returns the clean text to auto-send if threshold is hit.
  String? record({
    required String podId,
    required String rawText,
    required String senderKey,
    double? nowSeconds,
  }) {
    if (!enabled) return null;
    final clean = rawText.trim();
    if (clean.isEmpty) return null;
    final norm = normalizeChatText(clean);
    if (norm.isEmpty) return null;

    final ts = nowSeconds ?? (DateTime.now().millisecondsSinceEpoch / 1000.0);
    if (_lastSentAt != null && (ts - _lastSentAt!) < cooldownSeconds) {
      return null;
    }

    final bucket = '$podId|$norm';
    final cutoff = ts - windowSeconds;
    final existing = (_hits[bucket] ?? const <({double ts, String sender})>[])
        .where((e) => e.ts >= cutoff)
        .toList();
    existing.add((ts: ts, sender: senderKey.isEmpty ? 'unknown' : senderKey));
    _hits[bucket] = existing;

    final count = distinctUsers
        ? existing.map((e) => e.sender).toSet().length
        : existing.length;

    if (count >= threshold) {
      _hits.clear();
      _lastSentAt = ts;
      return clean.length > 1024 ? clean.substring(0, 1024) : clean;
    }
    return null;
  }
}
