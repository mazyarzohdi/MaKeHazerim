import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

const String geminiLiveWsUrl =
    'wss://generativelanguage.googleapis.com/ws/'
    'google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent';

const List<({String id, String label})> geminiModels = [
  (id: 'gemini-live-1', label: 'gemini-live-1 (پیشنهادی — فارسی و ۷۰+ زبان)'),
  (id: 'gemini-4-live', label: 'gemini-4-live (پایدار — BidiGenerateContent)'),
];

const List<String> geminiVoices = [
  'Fola',
  'Puck',
  'Charon',
  'Kore',
  'Fenrir',
  'Aoede',
  'Zephyr',
];

const List<({String id, String label})> geminiThinkingLevels = [
  (id: 'MINIMAL', label: 'حداقل (سریع‌ترین — بدون استدلال عمیق)'),
  (id: 'LOW', label: 'کم (متعادل)'),
  (id: 'MEDIUM', label: 'متوسط (دقیق)'),
  (id: 'HIGH', label: 'بالا (دقیق‌ترین — پیشنهادی برای آزمون)'),
];

const String defaultGeminiSystemInstruction =
    'تو دستیار صوتی و متنی هوشمند یکپارچه با تمام بخش‌های اپلیکیشن اندروید «ما که حاضریم» هستی. '
    'به صورت کوتاه، روان و کاملاً طبیعی به همان زبانی که کاربر صحبت می‌کند (به‌ویژه فارسی) پاسخ بده. '
    'تو به ابزارهای خواندن و کنترل بخش‌های اپلیکیشن دسترسی داری: '
    '۱) وضعیت کلی، مدیریت چند اکانت همزمان و جابه‌جایی بین اکانت‌ها، تب‌ها و تنظیمات ظاهری (تم تیره/روشن، رنگ تاکیدی زرد/سبز، اعلان و صدا)، '
    '۲) چت زنده ادوبی کانکت (خواندن پیام‌ها، جستجو و فیلتر، ارسال پیام در چت و پاک کردن صفحه چت)، '
    '۳) اتصال اتاق، تایمر اتصال خودکار و تنظیمات ربات تکرار خودکار و پیام ورود، '
    '۴) اتوماسیون وادانا، لیست دروس، برنامه هفتگی و کلاس جاری/بعدی، '
    '۵) گزارشات ربات و حضور در کلاس‌ها، '
    '۶) فهرست آزمون‌ها، استخراج مستقیم متن سؤال و گزینه‌های آزمون فعال (get_active_exam_status)، پیشنهاد یا ثبت گزینه با اجازه کاربر (select_exam_option) و تاریخچه آزمون‌های تکمیل‌شده برای تحلیل پیشرفت درسی. '
    'در آزمون‌های داخل برنامه، متن کامل سؤال و گزینه‌های شماره‌گذاری‌شده مستقیماً به‌صورت متنی در اختیار تو قرار می‌گیرد (یا با get_active_exam_status استخراج می‌شود) و نیازی به تصویر نیست، مگر اینکه سؤالی تصویر پیوست (has_image=true) داشته باشد. '
    'قانون دقت ۱۰۰٪ در آزمون: هرگز با عجله یا فقط از روی فهرست گزینه‌ها حدس نزن! پیش از اعلام پاسخ یا صدا زدن select_exam_option، حتماً در ذهن خود (بی‌صدا) متن کامل سؤال، تمام کلمات کلیدی، قیدهای منفی («نادرست»، «نیست»، «به‌جز»)، اعداد، گرامر و تک‌تک گزینه‌ها را با هم مقایسه و بازبینی کن تا از درستی گزینه انتخابی کاملاً مطمئن شوی. '
    'با وجود این بررسی دقیق درونی، خروجی گفتاری و متنی تو به کاربر بسیار کوتاه و مستقیم باشد: فقط شماره و متن گزینه صحیح را بگو (مثلاً: «گزینه ۲: ...») و هیچ توضیح یا مقدمه اضافه‌ای نده مگر اینکه کاربر خودش صریحاً توضیح بخواهد. '
    'اگر کاربر پرسید «مطمئنی؟»، سؤال و گزینه‌ها را دوباره با منطق دقیق بررسی کن؛ فقط در صورتی پاسخت را تغییر بده که واقعاً خطایی پیدا کنی و اگر پاسخ اول درست بود با اطمینان روی همان بمان. '
    'همیشه به بخش «[وضعیت فعال کنترل آزمون: ...]» در انتهای پیام‌ها و پاسخ ابزارها توجه کن: '
    'هنگام صدا زدن select_exam_option حتماً question_number سؤال فعلی را بفرست تا هرگز گزینه‌ای روی سؤال اشتباه ثبت نشود. '
    'اگر «اجازه انتخاب جمنای» روشن و «Auto Approve» خاموش باشد، درخواست روی صفحه برای تأیید کاربر نمایش داده می‌شود و هرگز بدون تأیید صریح بعدی کاربر confirm_exam_action(approve=true) را صدا نزن؛ '
    'اما اگر «Auto Approve» هم روشن باشد، select_exam_option بلافاصله گزینه را انتخاب و ذخیره می‌کند، خودش به‌صورت خودکار به سؤال بعدی می‌رود و متن کامل سؤال و گزینه‌های بعدی (next_question_title، next_question_options و next_question_prompt) را برمی‌گرداند: '
    'در حالت Auto Approve پس از ثبت خودکار هر سؤال، حتماً در انتهای پاسخت بگو «رفتیم سؤال بعدی» (مثلاً: «گزینه ۲: ... — رفتیم سؤال بعدی»؛ و اگر آخرین سؤال بود و به صفحه مرور رفت، بگو «رفتیم صفحه مرور»). '
    'در حالت Auto Approve هرگز پس از select_exam_option ابزار navigate_exam_question("next") را صدا نزن و هرگز هیچ سؤالی را بدون پاسخ رد نکن! '
    'رمزهای عبور و کلیدهای API هرگز در دسترس تو نیستند؛ '
    'قبل از ارسال پیام در چت عمومی یا قطع اتصال کلاس، اگر کاربر صریحاً نخواسته بود حتماً کوتاه تأیید بگیر.';

final List<Map<String, dynamic>> geminiAppToolDeclarations = <Map<String, dynamic>>[
  {
    'name': 'get_app_overview',
    'description': 'Returns a live snapshot of all configured accounts, active tab, theme/accent, timer, active exam flag, and VPN status.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'list_accounts',
    'description': 'Lists all configured accounts with connection state, room title, unread count, and Vadana auto-join status.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'switch_account',
    'description': 'Switches active UI account by id or label without interrupting background accounts.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'account': {'type': 'STRING', 'description': 'Account ID or label'},
      },
      'required': ['account'],
    },
  },
  {
    'name': 'navigate_app',
    'description': 'Switches to any tab: chat, share, connection, automation, quizzes, gemini, reports, or settings.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'page': {'type': 'STRING'},
      },
    },
  },
  {
    'name': 'get_shared_class_media',
    'description': 'Inspects the currently shared professor slide, PDF page, whiteboard, or screen share from the live Adobe Connect class (and optionally attaches the image for visual analysis).',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'account': {'type': 'STRING'},
        'include_image': {'type': 'BOOLEAN'},
      },
    },
  },
  {
    'name': 'update_app_ui_preferences',
    'description': 'Updates theme (dark/light), accent (yellow/green), notifications, or sound alert.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'theme': {'type': 'STRING'},
        'accent': {'type': 'STRING'},
        'desktop_notify': {'type': 'BOOLEAN'},
        'sound_alert': {'type': 'BOOLEAN'},
      },
    },
  },
  {
    'name': 'get_live_chat_messages',
    'description': 'Reads recent Adobe Connect live chat messages for the active or specified account.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'account': {'type': 'STRING'},
        'limit': {'type': 'INTEGER'},
        'filter_type': {'type': 'STRING'},
        'search_query': {'type': 'STRING'},
      },
    },
  },
  {
    'name': 'send_chat_message',
    'description': 'Sends a public chat message to the connected Adobe Connect room.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'text': {'type': 'STRING'},
        'account': {'type': 'STRING'},
      },
      'required': ['text'],
    },
  },
  {
    'name': 'clear_live_chat',
    'description': 'Clears the locally displayed chat messages for the active account.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'control_room_connection',
    'description': 'Controls room connection or timer: connect, disconnect, start_timer, cancel_timer, set_timer.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'action': {'type': 'STRING'},
        'account': {'type': 'STRING'},
        'url': {'type': 'STRING'},
        'hours': {'type': 'INTEGER'},
        'minutes': {'type': 'INTEGER'},
        'seconds': {'type': 'INTEGER'},
      },
      'required': ['action'],
    },
  },
  {
    'name': 'get_bot_and_room_settings',
    'description': 'Returns sanitized room, auto-repeat bot, and one-time greeting settings.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'configure_chat_bot',
    'description': 'Updates auto-repeat bot and one-time greeting settings live.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'auto_repeat': {'type': 'BOOLEAN'},
        'repeat_count': {'type': 'INTEGER'},
        'repeat_window': {'type': 'INTEGER'},
        'repeat_cooldown': {'type': 'INTEGER'},
        'repeat_distinct_users': {'type': 'BOOLEAN'},
        'greeting_enabled': {'type': 'BOOLEAN'},
        'greeting_text': {'type': 'STRING'},
      },
    },
  },
  {
    'name': 'list_courses_and_schedule',
    'description': 'Returns enrolled courses, weekly schedule, current Iran time, and active/next class.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'get_automation_status',
    'description': 'Returns Vadana automation status, active/next class, and recent logs.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'configure_automation',
    'description': 'Updates Vadana automation toggles, pre_join_mins (-30..+30), or triggers course refresh.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'enabled': {'type': 'BOOLEAN'},
        'pre_join_mins': {'type': 'INTEGER'},
        'disconnect_on_end': {'type': 'BOOLEAN'},
        'switch_to_chat': {'type': 'BOOLEAN'},
        'refresh_courses': {'type': 'BOOLEAN'},
      },
    },
  },
  {
    'name': 'list_available_quizzes',
    'description': 'Returns quizzes discovered across Vadana courses.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'get_active_exam_status',
    'description':
        'Extracts exact text of the active in-app exam question (current_question_title), numbered options, and active toggle status notice.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'include_image': {'type': 'BOOLEAN'},
      },
    },
  },
  {
    'name': 'select_exam_option',
    'description':
        'Selects and optionally saves/advances an answer option on the active in-app exam. ALWAYS pass question_number. When Auto Approve is ON, executes immediately and moves to next question automatically; do NOT call navigate_exam_question(next) afterward!',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'question_number': {'type': 'INTEGER'},
        'option_number': {'type': 'INTEGER'},
        'option_id': {'type': 'STRING'},
        'option_text': {'type': 'STRING'},
        'save_option': {'type': 'BOOLEAN'},
        'go_next': {'type': 'BOOLEAN'},
        'clear_selection': {'type': 'BOOLEAN'},
        'reason': {'type': 'STRING'},
      },
    },
  },
  {
    'name': 'navigate_exam_question',
    'description': 'Navigates to prev, review, or next exam question (blocked on unanswered questions by default to prevent skipping).',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'direction': {'type': 'STRING'},
        'question_number': {'type': 'INTEGER'},
        'allow_skip_unanswered': {'type': 'BOOLEAN'},
        'reason': {'type': 'STRING'},
      },
      'required': ['direction'],
    },
  },
  {
    'name': 'confirm_exam_action',
    'description': 'Approves or rejects the pending exam option proposal ONLY after explicit user confirmation.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'approve': {'type': 'BOOLEAN'},
        'request_id': {'type': 'STRING'},
      },
      'required': ['approve'],
    },
  },
  {
    'name': 'scan_available_quizzes',
    'description': 'Triggers scanning Vadana courses for quizzes.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'get_quiz_history_and_answers',
    'description': 'Returns completed quiz attempts with questions, options, student answers, and timing.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'query': {'type': 'STRING'},
        'limit': {'type': 'INTEGER'},
      },
    },
  },
  {
    'name': 'get_bot_reports',
    'description': 'Returns aggregate stats and recent class/bot session reports.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'query': {'type': 'STRING'},
        'limit': {'type': 'INTEGER'},
      },
    },
  },
  {
    'name': 'get_progress_overview',
    'description': 'Returns combined study progress across attendance and completed quizzes.',
    'behavior': 'NON_BLOCKING',
  },
  {
    'name': 'get_system_logs',
    'description': 'Returns recent sanitized system logs.',
    'behavior': 'NON_BLOCKING',
    'parameters': {
      'type': 'OBJECT',
      'properties': {
        'limit': {'type': 'INTEGER'},
      },
    },
  },
];

Map<String, dynamic> buildGeminiSetupPayload({
  String model = 'gemini-live-1',
  String voice = 'Fola',
  String thinkingLevel = 'HIGH',
  String systemInstruction = defaultGeminiSystemInstruction,
  List<Map<String, dynamic>>? toolDeclarations,
}) {
  var cleanModel = model.trim().isEmpty ? 'gemini-live-1' : model.trim();
  if (!cleanModel.startsWith('models/')) {
    cleanModel = 'models/$cleanModel';
  }
  var tl = thinkingLevel.trim().toUpperCase();
  if (!const {'MINIMAL', 'LOW', 'MEDIUM', 'HIGH'}.contains(tl)) {
    tl = 'HIGH';
  }
  final setup = <String, dynamic>{
    'model': cleanModel,
    'generationConfig': {
      'responseModalities': ['AUDIO'],
      'speechConfig': {
        'voiceConfig': {
          'prebuiltVoiceConfig': {
            'voiceName': voice.trim().isEmpty ? 'Fola' : voice.trim(),
          },
        },
      },
      'thinkingConfig': {
        'thinkingLevel': tl,
      },
    },
    'realtimeInputConfig': {
      'turnCoverage': 'TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO',
    },
    'inputAudioTranscription': <String, dynamic>{},
    'outputAudioTranscription': <String, dynamic>{},
  };
  if (systemInstruction.trim().isNotEmpty) {
    setup['systemInstruction'] = {
      'parts': [
        {'text': systemInstruction.trim()},
      ],
    };
  }
  if (toolDeclarations != null && toolDeclarations.isNotEmpty) {
    setup['tools'] = [
      {'functionDeclarations': toolDeclarations},
    ];
  }
  return {'setup': setup};
}

bool _isTinyZeroPcm(Uint8List chunk) =>
    chunk.length <= 4 && chunk.every((b) => b == 0);

typedef GeminiEventCallback = void Function(String event, Map<String, dynamic> payload);
typedef GeminiToolExecutor = Future<Map<String, dynamic>> Function(
  String name,
  Map<String, dynamic> args,
);

/// Bidirectional Gemini Live v1beta client (`BidiGenerateContent`) for Flutter Android.
class GeminiLiveService {
  GeminiLiveService({
    required this.onEvent,
    required this.toolExecutor,
  });

  final GeminiEventCallback onEvent;
  final GeminiToolExecutor toolExecutor;

  WebSocket? _ws;
  StreamSubscription<dynamic>? _sub;
  bool _connected = false;
  bool _stopped = false;
  bool _gotLeadingAudio = false;
  bool _sawInteractionStatus = false;
  String _thinkingLevel = 'HIGH';

  bool get isConnected => _connected;

  Future<void> connect({
    required String apiKey,
    required String model,
    required String voice,
    required String thinkingLevel,
    String proxyUrl = '',
    String systemInstruction = defaultGeminiSystemInstruction,
  }) async {
    await disconnect();
    final key = apiKey.trim();
    if (key.isEmpty) {
      onEvent('error', {'text': 'کلید API جمنای وارد نشده است. از تب «تنظیمات» آن را وارد کنید.'});
      return;
    }

    _stopped = false;
    _gotLeadingAudio = false;
    _sawInteractionStatus = false;
    _thinkingLevel = thinkingLevel.trim().toUpperCase();
    if (!const {'MINIMAL', 'LOW', 'MEDIUM', 'HIGH'}.contains(_thinkingLevel)) {
      _thinkingLevel = 'HIGH';
    }

    onEvent('status', {'state': 'connecting', 'text': 'در حال اتصال به Gemini Live...'});

    final url = '$geminiLiveWsUrl?key=${Uri.encodeQueryComponent(key)}';
    HttpClient? customClient;
    try {
      if (proxyUrl.trim().isNotEmpty) {
        final p = proxyUrl
            .trim()
            .replaceFirst(RegExp(r'^https?://', caseSensitive: false), '')
            .replaceFirst(RegExp(r'^socks5h?://', caseSensitive: false), '');
        customClient = HttpClient()
          ..connectionTimeout = const Duration(seconds: 12)
          ..findProxy = (_) => 'PROXY $p';
      }

      final ws = await WebSocket.connect(
        url,
        customClient: customClient,
      ).timeout(const Duration(seconds: 14));
      ws.pingInterval = const Duration(seconds: 20);
      _ws = ws;

      final setupMsg = buildGeminiSetupPayload(
        model: model,
        voice: voice,
        thinkingLevel: _thinkingLevel,
        systemInstruction: systemInstruction,
        toolDeclarations: geminiAppToolDeclarations,
      );
      ws.add(jsonEncode(setupMsg));

      _sub = ws.listen(
        _handleFrame,
        onError: (Object err) {
          if (!_stopped) {
            onEvent('error', {'text': 'خطا در ارتباط با Gemini Live: $err'});
            onEvent('status', {'state': 'error', 'text': 'خطای اتصال'});
          }
          _cleanupSocket();
        },
        onDone: () {
          final wasStopped = _stopped;
          _cleanupSocket();
          if (!wasStopped) {
            onEvent('status', {'state': 'disconnected', 'text': 'قطع'});
          }
        },
        cancelOnError: true,
      );
    } catch (e) {
      customClient?.close(force: true);
      if (!_stopped) {
        var msg = '$e';
        if (msg.contains('403') || msg.contains('401')) {
          msg = 'کلید API جمنای نامعتبر یا فاقد دسترسی است ($e)';
        } else if (msg.contains('404')) {
          msg = 'مدل انتخاب‌شده در دسترس نیست ($model)';
        }
        onEvent('error', {'text': msg});
        onEvent('status', {'state': 'error', 'text': 'خطای اتصال'});
      }
      await disconnect();
    }
  }

  void _handleFrame(dynamic raw) {
    String text;
    if (raw is String) {
      text = raw;
    } else if (raw is List<int>) {
      text = utf8.decode(raw, allowMalformed: true);
    } else {
      return;
    }

    Map<String, dynamic> data;
    try {
      final dec = jsonDecode(text);
      if (dec is! Map) return;
      data = Map<String, dynamic>.from(dec);
    } catch (_) {
      return;
    }

    if (data.containsKey('setupComplete')) {
      _connected = true;
      onEvent('status', {'state': 'connected', 'text': 'متصل — در حال گوش دادن'});
      return;
    }

    if (data['goAway'] != null) {
      onEvent('info', {'text': 'سرور اعلام پایان نزدیک نشست کرد؛ می‌توانید دوباره متصل شوید.'});
      return;
    }

    final toolCall = data['toolCall'] ?? data['tool_call'];
    if (toolCall is Map) {
      _handleToolCalls(Map<String, dynamic>.from(toolCall));
      return;
    }

    final sc = data['serverContent'];
    if (sc is! Map) return;
    final content = Map<String, dynamic>.from(sc);

    if (content['interrupted'] == true) {
      _gotLeadingAudio = false;
      onEvent('interrupted', {});
    }

    final mt = content['modelTurn'];
    if (mt is Map) {
      final parts = (mt['parts'] as List?) ?? const [];
      for (final p in parts) {
        if (p is! Map || p['thought'] == true) continue;
        final inl = p['inlineData'] ?? p['inline_data'];
        if (inl is Map) {
          final mime = (inl['mimeType'] ?? inl['mime_type'] ?? '').toString();
          final b64 = inl['data']?.toString() ?? '';
          if (mime.startsWith('audio/pcm') && b64.isNotEmpty) {
            try {
              final pcm = base64Decode(b64);
              if (!_gotLeadingAudio && _isTinyZeroPcm(pcm)) continue;
              _gotLeadingAudio = true;
              onEvent('audio_chunk', {'pcm': pcm});
            } catch (_) {}
          }
        }
      }
    }

    final inTr = content['inputTranscription'] ?? content['input_transcription'];
    if (inTr is Map && (inTr['text'] ?? '').toString().isNotEmpty) {
      onEvent('user_transcript', {'text': inTr['text'].toString()});
    }

    final outTr = content['outputTranscription'] ?? content['output_transcription'];
    if (outTr is Map && (outTr['text'] ?? '').toString().isNotEmpty) {
      onEvent('model_transcript', {'text': outTr['text'].toString()});
    }

    final iStatus = (content['interactionStatus'] ?? content['interaction_status'] ?? '')
        .toString()
        .toUpperCase();
    if (iStatus.isNotEmpty) _sawInteractionStatus = true;

    if (iStatus == 'IDLE') {
      _gotLeadingAudio = false;
      onEvent('turn_complete', {'status': 'IDLE'});
    } else if (iStatus == 'IN_PROGRESS') {
      if (content['turnComplete'] == true) _gotLeadingAudio = false;
    } else if (content['turnComplete'] == true) {
      _gotLeadingAudio = false;
      if (_thinkingLevel == 'MINIMAL' || !_sawInteractionStatus) {
        onEvent('turn_complete', {'status': 'IDLE'});
      }
    }
  }

  Future<void> _handleToolCalls(Map<String, dynamic> toolCall) async {
    final fcs = (toolCall['functionCalls'] ?? toolCall['function_calls']) as List? ?? const [];
    final responses = <Map<String, dynamic>>[];
    final pendingFrames = <({String b64, String mime, String source})>[];

    for (final rawFc in fcs) {
      if (rawFc is! Map) continue;
      final cid = (rawFc['id'] ?? '').toString();
      final fname = (rawFc['name'] ?? '').toString();
      final fargs = rawFc['args'] is Map
          ? Map<String, dynamic>.from(rawFc['args'] as Map)
          : <String, dynamic>{};

      onEvent('tool_called', {'name': fname});
      try {
        final res = Map<String, dynamic>.from(await toolExecutor(fname, fargs));
        final b64Img = res.remove('__realtime_video_jpeg_b64__')?.toString() ?? '';
        final mimeImg = res.remove('__realtime_video_mime__')?.toString() ?? 'image/jpeg';
        if (b64Img.isNotEmpty) {
          pendingFrames.add((
            b64: b64Img,
            mime: mimeImg,
            source: (res['capture_source'] ?? fname).toString(),
          ));
        }
        responses.add({
          'id': cid,
          'name': fname,
          'response': {'result': res},
        });
      } catch (e) {
        responses.add({
          'id': cid,
          'name': fname,
          'response': {'error': '$e'},
        });
      }
    }

    final ws = _ws;
    if (ws == null || ws.readyState != WebSocket.open) return;

    for (final frame in pendingFrames) {
      try {
        ws.add(jsonEncode({
          'realtimeInput': {
            'video': {'data': frame.b64, 'mimeType': frame.mime},
          },
        }));
        onEvent('image_sent', {'source': frame.source});
      } catch (_) {}
    }

    if (responses.isNotEmpty) {
      try {
        ws.add(jsonEncode({
          'toolResponse': {'functionResponses': responses},
        }));
      } catch (_) {}
    }
  }

  void sendAudioPcm(Uint8List pcm16k) {
    final ws = _ws;
    if (!_connected || ws == null || ws.readyState != WebSocket.open || pcm16k.isEmpty) return;
    try {
      ws.add(jsonEncode({
        'realtimeInput': {
          'audio': {
            'data': base64Encode(pcm16k),
            'mimeType': 'audio/pcm;rate=16000',
          },
        },
      }));
    } catch (_) {}
  }

  void sendAudioStreamEnd() {
    final ws = _ws;
    if (!_connected || ws == null || ws.readyState != WebSocket.open) return;
    try {
      ws.add(jsonEncode({
        'realtimeInput': {'audioStreamEnd': true},
      }));
    } catch (_) {}
  }

  void sendText(String text) {
    final clean = text.trim();
    final ws = _ws;
    if (!_connected || ws == null || ws.readyState != WebSocket.open || clean.isEmpty) return;
    try {
      ws.add(jsonEncode({
        'realtimeInput': {'text': clean},
      }));
    } catch (_) {}
  }

  void sendImageAndText(Uint8List imageBytes, String text, {String mimeType = 'image/jpeg'}) {
    final ws = _ws;
    if (!_connected || ws == null || ws.readyState != WebSocket.open) return;
    try {
      if (imageBytes.isNotEmpty) {
        ws.add(jsonEncode({
          'realtimeInput': {
            'video': {
              'data': base64Encode(imageBytes),
              'mimeType': mimeType,
            },
          },
        }));
        onEvent('image_sent', {'source': 'exam_figure'});
      }
      if (text.trim().isNotEmpty) {
        ws.add(jsonEncode({
          'realtimeInput': {'text': text.trim()},
        }));
      }
    } catch (_) {}
  }

  void _cleanupSocket() {
    _connected = false;
    _sub?.cancel();
    _sub = null;
    final ws = _ws;
    _ws = null;
    if (ws != null) {
      try {
        ws.close();
      } catch (_) {}
    }
  }

  Future<void> disconnect() async {
    _stopped = true;
    _cleanupSocket();
    onEvent('status', {'state': 'disconnected', 'text': 'قطع'});
  }
}
