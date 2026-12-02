// NAJDA driver app.
// 1) Network: WebSocket /ws?role=vehicle&vehicle_id=phone-1 -> spoken alert.
// 2) No network: scans BLE for the beacon on the ambulance (manufacturer data 0xFFFF, "NJD", type)
//    and warns offline.
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_blue_plus/flutter_blue_plus.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

void main() => runApp(const NajdaApp());

class NajdaApp extends StatelessWidget {
  const NajdaApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp(
        debugShowCheckedModeBanner: false,
        title: 'نجدة',
        theme: ThemeData(brightness: Brightness.dark, scaffoldBackgroundColor: const Color(0xFF0B0D12), useMaterial3: true),
        builder: (c, child) => Directionality(textDirection: TextDirection.rtl, child: child!),
        home: const HomePage(),
      );
}

class NajdaAlert {
  final String kind; // yield_right | evacuate | hazard_ahead
  final String text;
  final String channel; // network | ble
  NajdaAlert(this.kind, this.text, this.channel);
}

class HomePage extends StatefulWidget {
  const HomePage({super.key});
  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  final tts = FlutterTts();
  final serverCtl = TextEditingController(text: 'ws://192.168.1.10:8000');
  final idCtl = TextEditingController(text: 'phone-1');
  WebSocketChannel? ch;
  StreamSubscription? bleSub;
  bool online = false;
  NajdaAlert? current;
  DateTime lastBle = DateTime.fromMillisecondsSinceEpoch(0);
  Timer? hideTimer, retry;

  @override
  void initState() {
    super.initState();
    _init();
  }

  Future<void> _init() async {
    final p = await SharedPreferences.getInstance();
    serverCtl.text = p.getString('server') ?? serverCtl.text;
    idCtl.text = p.getString('vid') ?? idCtl.text;
    await tts.setLanguage('ar-EG');
    await tts.setSpeechRate(0.5);
    await [Permission.bluetoothScan, Permission.bluetoothConnect, Permission.location].request();
    _connect();
    _startBle();
  }

  void _connect() async {
    final p = await SharedPreferences.getInstance();
    await p.setString('server', serverCtl.text.trim());
    await p.setString('vid', idCtl.text.trim());
    ch?.sink.close();
    final uri = Uri.parse('${serverCtl.text.trim()}/ws?role=vehicle&vehicle_id=${idCtl.text.trim()}');
    try {
      ch = WebSocketChannel.connect(uri);
      await ch!.ready;
      setState(() => online = true);
      ch!.stream.listen((raw) {
        final m = jsonDecode(raw as String);
        if (m['type'] == 'alert') {
          final a = m['alert'];
          _show(NajdaAlert(a['kind'], a['text_ar'], a['channel'] ?? 'network'));
        }
      }, onDone: _lost, onError: (_) => _lost());
    } catch (_) {
      _lost();
    }
  }

  void _lost() {
    if (mounted) setState(() => online = false);
    retry?.cancel();
    retry = Timer(const Duration(seconds: 3), _connect);
  }

  void _startBle() {
    FlutterBluePlus.startScan(continuousUpdates: true, androidScanMode: AndroidScanMode.lowLatency);
    bleSub = FlutterBluePlus.onScanResults.listen((results) {
      for (final r in results) {
        final md = r.advertisementData.manufacturerData[0xFFFF];
        if (md == null || md.length < 4) continue;
        if (md[0] != 0x4E || md[1] != 0x4A || md[2] != 0x44) continue; // "NJD"
        if (DateTime.now().difference(lastBle).inSeconds < 15) continue;
        lastBle = DateTime.now();
        final who = md[3] == 2 ? 'عربية مطافي' : 'عربية إسعاف';
        _show(NajdaAlert('yield_right', '$who قريبة منك جدًا. افسح يمين.', 'ble'));
      }
    });
  }

  void _show(NajdaAlert a) {
    HapticFeedback.heavyImpact();
    setState(() => current = a);
    tts.speak(a.text);
    hideTimer?.cancel();
    hideTimer = Timer(const Duration(seconds: 12), () => setState(() => current = null));
  }

  @override
  void dispose() {
    bleSub?.cancel();
    ch?.sink.close();
    FlutterBluePlus.stopScan();
    super.dispose();
  }

  Color _color(String k) => k == 'yield_right' ? const Color(0xFF16A34A) : k == 'evacuate' ? const Color(0xFFF59E0B) : const Color(0xFFFF3B1F);
  IconData _icon(String k) => k == 'yield_right' ? Icons.turn_right : k == 'evacuate' ? Icons.exit_to_app : Icons.warning_amber;

  @override
  Widget build(BuildContext context) {
    final a = current;
    if (a != null) {
      return Scaffold(
        backgroundColor: _color(a.kind),
        body: SafeArea(
          child: GestureDetector(
            onTap: () => setState(() => current = null),
            child: Center(
              child: Padding(
                padding: const EdgeInsets.all(28),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  Icon(_icon(a.kind), size: 140, color: Colors.white),
                  const SizedBox(height: 24),
                  Text(a.text, textAlign: TextAlign.center, style: const TextStyle(fontSize: 34, fontWeight: FontWeight.w900, color: Colors.white, height: 1.4)),
                  const SizedBox(height: 18),
                  Text(a.channel == 'ble' ? 'وصل بالبلوتوث من غير نت' : 'نجدة', style: const TextStyle(color: Colors.white70, fontSize: 16)),
                ]),
              ),
            ),
          ),
        ),
      );
    }
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('نجدة', style: TextStyle(fontSize: 48, fontWeight: FontWeight.w900, color: Color(0xFFFF3B1F))),
            const Text('سوق وانت مطمّن. هننبّهك بالصوت لو فيه إسعاف وراك أو خطر قدامك.', style: TextStyle(fontSize: 16, color: Colors.white70)),
            const SizedBox(height: 32),
            Row(children: [
              Icon(online ? Icons.wifi : Icons.wifi_off, color: online ? Colors.greenAccent : Colors.redAccent),
              const SizedBox(width: 8),
              Text(online ? 'متصل بالشبكة' : 'من غير شبكة · بلوتوث شغال'),
            ]),
            const Spacer(),
            TextField(controller: serverCtl, decoration: const InputDecoration(labelText: 'السيرفر')),
            TextField(controller: idCtl, decoration: const InputDecoration(labelText: 'رقم العربية في المحاكاة')),
            const SizedBox(height: 12),
            FilledButton(onPressed: _connect, child: const Text('اتصال')),
            TextButton(onPressed: () => _show(NajdaAlert('yield_right', 'تجربة: عربية إسعاف جاية وراك على بعد 300 متر. افسح يمين.', 'network')), child: const Text('تجربة التنبيه')),
          ]),
        ),
      ),
    );
  }
}
