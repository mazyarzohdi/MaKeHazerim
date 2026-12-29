import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';

import '../../domain/models/app_models.dart';

class AndroidPlatformService {
  AndroidPlatformService();

  static const MethodChannel _method = MethodChannel('ir.makehazerim.app/platform');
  static const EventChannel _micChannel = EventChannel('ir.makehazerim.app/mic_stream');
  static const EventChannel _classMicChannel = EventChannel('ir.makehazerim.app/class_mic_stream');
  static const EventChannel _nativeEventsChannel = EventChannel('ir.makehazerim.app/native_events');

  Stream<Uint8List>? _micStream;
  Stream<({String accountId, Uint8List flvPayload, double rms})>? _classMicStream;
  Stream<Map<String, dynamic>>? _nativeEvents;
  final Map<String, String> _memorySecureFallback = <String, String>{};

  bool get isAndroid => Platform.isAndroid;

  Stream<Uint8List> get micPcmStream {
    if (!isAndroid) return const Stream<Uint8List>.empty();
    _micStream ??= _micChannel
        .receiveBroadcastStream()
        .where((e) => e is Uint8List)
        .cast<Uint8List>();
    return _micStream!;
  }

  Stream<({String accountId, Uint8List flvPayload, double rms})> get classMicEncodedStream {
    if (!isAndroid) return const Stream.empty();
    _classMicStream ??= _classMicChannel.receiveBroadcastStream().where((e) => e is Map).map((e) {
      final m = Map<dynamic, dynamic>.from(e as Map);
      return (
        accountId: (m['accountId'] ?? '').toString(),
        flvPayload: m['flvPayload'] is Uint8List ? (m['flvPayload'] as Uint8List) : Uint8List(0),
        rms: (m['rms'] as num?)?.toDouble() ?? 0.0,
      );
    });
    return _classMicStream!;
  }

  Stream<Map<String, dynamic>> get nativeEvents {
    if (!isAndroid) return const Stream<Map<String, dynamic>>.empty();
    _nativeEvents ??= _nativeEventsChannel
        .receiveBroadcastStream()
        .where((e) => e is Map)
        .map((e) => Map<String, dynamic>.from(e as Map));
    return _nativeEvents!;
  }

  Future<Directory> getAppDataDir() async {
    if (isAndroid) {
      try {
        final path = await _method.invokeMethod<String>('getAppDataDir');
        if (path != null && path.isNotEmpty) {
          final dir = Directory(path);
          if (!await dir.exists()) await dir.create(recursive: true);
          return dir;
        }
      } catch (_) {}
    }
    final fallback = Directory('${Directory.systemTemp.path}/makehazerim_test_data');
    if (!await fallback.exists()) await fallback.create(recursive: true);
    return fallback;
  }

  Future<AndroidPermissionsStatus> getPermissionsStatus() async {
    if (!isAndroid) {
      return const AndroidPermissionsStatus(
        batteryOptimizationIgnored: true,
        notificationsGranted: true,
        exactAlarmGranted: true,
        microphoneGranted: true,
        foregroundServiceRunning: false,
        androidSdkInt: 35,
        manufacturer: 'Preview',
        hasOemAutostartScreen: true,
      );
    }
    try {
      final map = await _method.invokeMethod<Map<dynamic, dynamic>>('getPermissionsStatus');
      if (map != null) return AndroidPermissionsStatus.fromMap(map);
    } catch (_) {}
    return const AndroidPermissionsStatus();
  }

  Future<bool> requestBatteryOptimization() async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('requestBatteryOptimization')) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<bool> requestNotifications() async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('requestNotifications')) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<bool> requestExactAlarm() async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('requestExactAlarm')) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<bool> requestMicrophone() async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('requestMicrophone')) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<bool> openOemAutostartSettings() async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('openOemAutostartSettings')) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<void> openAppSettings() async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('openAppSettings');
    } catch (_) {}
  }

  Future<void> setBootAutomationFlag(bool enabled) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('setBootAutomationFlag', {'enabled': enabled});
    } catch (_) {}
  }

  Future<bool> startForegroundService({
    required String title,
    required String text,
    bool withMic = false,
  }) async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('startForegroundService', {
            'title': title,
            'text': text,
            'withMic': withMic,
          })) ??
          false;
    } catch (_) {
      return false;
    }
  }

  Future<void> stopForegroundService() async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('stopForegroundService');
    } catch (_) {}
  }

  Future<bool> scheduleExactAlarm({
    required int alarmId,
    required DateTime triggerAt,
    required String title,
    required String body,
  }) async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('scheduleExactAlarm', {
            'alarmId': alarmId,
            'triggerAtMs': triggerAt.millisecondsSinceEpoch,
            'title': title,
            'body': body,
          })) ??
          false;
    } catch (_) {
      return false;
    }
  }

  Future<void> cancelExactAlarm(int alarmId) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('cancelExactAlarm', {'alarmId': alarmId});
    } catch (_) {}
  }

  Future<void> showNotification({
    required int id,
    required String title,
    required String body,
  }) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('showNotification', {
        'id': id,
        'title': title,
        'body': body,
      });
    } catch (_) {}
  }

  Future<void> playNotificationTone() async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('playNotificationTone');
    } catch (_) {}
  }

  Future<NetworkVpnStatus> getNetworkVpnStatus() async {
    if (!isAndroid) {
      return const NetworkVpnStatus(
        viaVpn: false,
        vpnActive: false,
        mode: 'direct',
        transport: 'Wi-Fi',
        hasWifi: true,
        hasInternet: true,
        detail: 'محیط تست (بدون VPN)',
      );
    }
    try {
      final map = await _method.invokeMethod<Map<dynamic, dynamic>>('getNetworkVpnStatus');
      if (map != null) return NetworkVpnStatus.fromMap(map);
    } catch (_) {}
    return const NetworkVpnStatus();
  }

  Future<({bool ready, String host, int port, bool vpnActive, String physicalTransport})>
      getDirectBypassConfig() async {
    if (!isAndroid) {
      return (ready: false, host: '127.0.0.1', port: 0, vpnActive: false, physicalTransport: '');
    }
    try {
      final map = await _method.invokeMethod<Map<dynamic, dynamic>>('getDirectBypassConfig');
      if (map != null) {
        return (
          ready: map['ready'] == true,
          host: (map['host'] ?? '127.0.0.1').toString(),
          port: (map['port'] as num?)?.toInt() ?? 0,
          vpnActive: map['vpnActive'] == true,
          physicalTransport: (map['physicalTransport'] ?? '').toString(),
        );
      }
    } catch (_) {}
    return (ready: false, host: '127.0.0.1', port: 0, vpnActive: false, physicalTransport: '');
  }

  Future<({bool ok, bool vpnActive, bool bypassVerified, String transport, String detail})>
      probeDirectBypass({String host = 'vadamap.ec.iau.ir', int port = 443}) async {
    if (!isAndroid) {
      return (
        ok: true,
        vpnActive: false,
        bypassVerified: true,
        transport: 'Wi-Fi',
        detail: 'اتصال مستقیم در محیط تست فعال است.',
      );
    }
    try {
      final map = await _method.invokeMethod<Map<dynamic, dynamic>>('probeDirectBypass', {
        'host': host,
        'port': port,
      });
      if (map != null) {
        return (
          ok: map['ok'] == true,
          vpnActive: map['vpnActive'] == true,
          bypassVerified: map['bypassVerified'] == true,
          transport: (map['transport'] ?? '').toString(),
          detail: (map['detail'] ?? '').toString(),
        );
      }
    } catch (e) {
      return (
        ok: false,
        vpnActive: false,
        bypassVerified: false,
        transport: '',
        detail: '$e',
      );
    }
    return (
      ok: false,
      vpnActive: false,
      bypassVerified: false,
      transport: '',
      detail: 'پاسخی از بررسی شبکه دریافت نشد.',
    );
  }

  Future<bool> openVpnSettings() async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('openVpnSettings')) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<void> secureWrite(String key, String value) async {
    if (!isAndroid) {
      if (value.isEmpty) {
        _memorySecureFallback.remove(key);
      } else {
        _memorySecureFallback[key] = value;
      }
      return;
    }
    try {
      await _method.invokeMethod<bool>('secureWrite', {'key': key, 'value': value});
    } catch (_) {}
  }

  Future<String> secureRead(String key) async {
    if (!isAndroid) return _memorySecureFallback[key] ?? '';
    try {
      return (await _method.invokeMethod<String>('secureRead', {'key': key})) ?? '';
    } catch (_) {
      return '';
    }
  }

  Future<void> secureDelete(String key) async {
    if (!isAndroid) {
      _memorySecureFallback.remove(key);
      return;
    }
    try {
      await _method.invokeMethod<bool>('secureDelete', {'key': key});
    } catch (_) {}
  }

  Future<bool> startMicCapture() async {
    if (!isAndroid) return false;
    try {
      return (await _method.invokeMethod<bool>('startMicCapture')) ?? false;
    } catch (_) {
      return false;
    }
  }

  Future<void> stopMicCapture() async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('stopMicCapture');
    } catch (_) {}
  }

  Future<bool> initAudioPlayback({int sampleRate = 24000}) async {
    if (!isAndroid) return false;
    try {
      return (await _method.invokeMethod<bool>('initAudioPlayback', {'sampleRate': sampleRate})) ??
          false;
    } catch (_) {
      return false;
    }
  }

  Future<void> writeAudioPcm(Uint8List pcm) async {
    if (!isAndroid || pcm.isEmpty) return;
    try {
      await _method.invokeMethod<bool>('writeAudioPcm', {'pcm': pcm});
    } catch (_) {}
  }

  Future<void> flushAudioPlayback() async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('flushAudioPlayback');
    } catch (_) {}
  }

  Future<void> stopAudioPlayback() async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('stopAudioPlayback');
    } catch (_) {}
  }

  Future<void> setSpeakerphone(bool enabled) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('setSpeakerphone', {'enabled': enabled});
    } catch (_) {}
  }

  Future<bool> shareTextFile({
    required String fileName,
    required String content,
    String mimeType = 'text/plain',
  }) async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('shareTextFile', {
            'fileName': fileName,
            'content': content,
            'mimeType': mimeType,
          })) ??
          false;
    } catch (_) {
      return false;
    }
  }

  Future<bool> openUrl(String url) async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('openUrl', {'url': url})) ?? false;
    } catch (_) {
      return false;
    }
  }

  // ---- Shared Class Media (PDF, Live VoIP Voice, Live Screen Share, Gallery) ----

  Future<({bool ok, int pageCount, String error})> openPdfDocument(
    String docId,
    Uint8List bytes,
  ) async {
    if (!isAndroid) {
      return (ok: false, pageCount: 0, error: 'PDF renderer requires Android');
    }
    try {
      final res = await _method.invokeMethod<Map<dynamic, dynamic>>('openPdfDocument', {
        'docId': docId,
        'bytes': bytes,
      });
      if (res != null && res['ok'] == true) {
        return (
          ok: true,
          pageCount: (res['pageCount'] as num?)?.toInt() ?? 0,
          error: '',
        );
      }
      return (ok: false, pageCount: 0, error: (res?['error'] ?? 'unknown').toString());
    } catch (e) {
      return (ok: false, pageCount: 0, error: '$e');
    }
  }

  Future<({bool ok, Uint8List bytes, int width, int height, int pageNum, int pageCount, String error})>
      renderPdfPage(
    String docId,
    int pageNum, {
    int maxWidth = 1440,
  }) async {
    if (!isAndroid) {
      return (
        ok: false,
        bytes: Uint8List(0),
        width: 0,
        height: 0,
        pageNum: pageNum,
        pageCount: 0,
        error: 'PDF renderer requires Android',
      );
    }
    try {
      final res = await _method.invokeMethod<Map<dynamic, dynamic>>('renderPdfPage', {
        'docId': docId,
        'pageNum': pageNum,
        'maxWidth': maxWidth,
      });
      if (res != null && res['ok'] == true && res['pngBytes'] is Uint8List) {
        return (
          ok: true,
          bytes: res['pngBytes'] as Uint8List,
          width: (res['width'] as num?)?.toInt() ?? 0,
          height: (res['height'] as num?)?.toInt() ?? 0,
          pageNum: (res['pageNum'] as num?)?.toInt() ?? pageNum,
          pageCount: (res['pageCount'] as num?)?.toInt() ?? 0,
          error: '',
        );
      }
      return (
        ok: false,
        bytes: Uint8List(0),
        width: 0,
        height: 0,
        pageNum: pageNum,
        pageCount: 0,
        error: (res?['error'] ?? 'render failed').toString(),
      );
    } catch (e) {
      return (
        ok: false,
        bytes: Uint8List(0),
        width: 0,
        height: 0,
        pageNum: pageNum,
        pageCount: 0,
        error: '$e',
      );
    }
  }

  Future<void> closePdfDocument(String docId) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('closePdfDocument', {'docId': docId});
    } catch (_) {}
  }

  Future<void> configureClassVoice({
    bool? muted,
    double? volume,
    String? activeAccountId,
    bool? activeAccountOnly,
  }) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('configureClassVoice', {
        'muted': ?muted,
        'volume': ?volume,
        'activeAccountId': ?activeAccountId,
        'activeAccountOnly': ?activeAccountOnly,
      });
    } catch (_) {}
  }

  Future<String> feedClassAudioPacket({
    required String accountId,
    required String speakerKey,
    required String speakerName,
    required Uint8List payload,
  }) async {
    if (!isAndroid || payload.isEmpty) return '';
    try {
      return (await _method.invokeMethod<String>('feedClassAudioPacket', {
            'accountId': accountId,
            'speakerKey': speakerKey,
            'speakerName': speakerName,
            'payload': payload,
          })) ??
          '';
    } catch (_) {
      return '';
    }
  }

  Future<void> removeClassVoiceSpeaker(String accountId, String speakerKey) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('removeClassVoiceSpeaker', {
        'accountId': accountId,
        'speakerKey': speakerKey,
      });
    } catch (_) {}
  }

  Future<void> clearClassVoiceAccount(String accountId) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('clearClassVoiceAccount', {
        'accountId': accountId,
      });
    } catch (_) {}
  }

  Future<({bool ok, String error})> startClassMicPublish({
    required String accountId,
    bool muted = false,
  }) async {
    if (!isAndroid) return (ok: true, error: '');
    try {
      final res = await _method.invokeMethod<Map<dynamic, dynamic>>('startClassMicPublish', {
        'accountId': accountId,
        'muted': muted,
      });
      if (res != null && res['ok'] == true) {
        return (ok: true, error: '');
      }
      return (ok: false, error: (res?['error'] ?? 'خطا در شروع میکروفون').toString());
    } catch (e) {
      return (ok: false, error: '$e');
    }
  }

  Future<void> setClassMicMuted(bool muted) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('setClassMicMuted', {'muted': muted});
    } catch (_) {}
  }

  Future<void> stopClassMicPublish() async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('stopClassMicPublish');
    } catch (_) {}
  }

  Future<({bool ok, Uint8List jpegBytes, int width, int height, String codec})> feedClassVideoPacket({
    required String streamKey,
    required Uint8List payload,
    int maxWidth = 1440,
  }) async {
    if (!isAndroid || payload.isEmpty) {
      return (ok: false, jpegBytes: Uint8List(0), width: 0, height: 0, codec: '');
    }
    try {
      final res = await _method.invokeMethod<Map<dynamic, dynamic>>('feedClassVideoPacket', {
        'streamKey': streamKey,
        'payload': payload,
        'maxWidth': maxWidth,
      });
      if (res != null && res['ok'] == true && res['jpegBytes'] is Uint8List) {
        return (
          ok: true,
          jpegBytes: res['jpegBytes'] as Uint8List,
          width: (res['width'] as num?)?.toInt() ?? 0,
          height: (res['height'] as num?)?.toInt() ?? 0,
          codec: (res['codec'] ?? '').toString(),
        );
      }
    } catch (_) {}
    return (ok: false, jpegBytes: Uint8List(0), width: 0, height: 0, codec: '');
  }

  Future<void> closeClassVideoStream(String streamKey) async {
    if (!isAndroid) return;
    try {
      await _method.invokeMethod<bool>('closeClassVideoStream', {'streamKey': streamKey});
    } catch (_) {}
  }

  Future<({bool ok, String path, String error})> saveImageToGallery({
    required Uint8List bytes,
    required String fileName,
    String mimeType = 'image/png',
  }) async {
    if (!isAndroid) return (ok: true, path: 'preview/$fileName', error: '');
    try {
      final res = await _method.invokeMethod<Map<dynamic, dynamic>>('saveImageToGallery', {
        'bytes': bytes,
        'fileName': fileName,
        'mimeType': mimeType,
      });
      if (res != null && res['ok'] == true) {
        return (ok: true, path: (res['path'] ?? '').toString(), error: '');
      }
      return (ok: false, path: '', error: (res?['error'] ?? 'خطا در ذخیره').toString());
    } catch (e) {
      return (ok: false, path: '', error: '$e');
    }
  }

  Future<bool> shareImageFile({
    required Uint8List bytes,
    required String fileName,
    String mimeType = 'image/png',
  }) async {
    if (!isAndroid) return true;
    try {
      return (await _method.invokeMethod<bool>('shareImageFile', {
            'bytes': bytes,
            'fileName': fileName,
            'mimeType': mimeType,
          })) ??
          false;
    } catch (_) {
      return false;
    }
  }
}
