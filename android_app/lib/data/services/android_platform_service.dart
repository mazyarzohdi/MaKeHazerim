import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';

import '../../domain/models/app_models.dart';

class AndroidPlatformService {
  AndroidPlatformService();

  static const MethodChannel _method = MethodChannel('ir.makehazerim.app/platform');
  static const EventChannel _micChannel = EventChannel('ir.makehazerim.app/mic_stream');
  static const EventChannel _nativeEventsChannel = EventChannel('ir.makehazerim.app/native_events');

  Stream<Uint8List>? _micStream;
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
}
