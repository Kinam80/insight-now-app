import 'package:flutter/material.dart';
import 'package:google_mobile_ads/google_mobile_ads.dart';
import 'package:provider/provider.dart';

import 'package:supabase_flutter/supabase_flutter.dart'; // 1. 필수 추가
import 'auth_provider.dart';
import 'services/background_music_controller.dart';
import 'services/server_failover.dart';

// Supabase 접속 정보
const String supabaseUrl = 'https://ckzaqaxhzbqydiwrbkas.supabase.co';
const String supabaseKey =
    'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImNremFxYXhoemJxeWRpd3Jia2FzIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzkxMDQyNzAsImV4cCI6MjA5NDY4MDI3MH0.acAAQoLzzCraWiUl-hS3lMx0k1ndf0GSgpkoQVozQm0';

void main() async {
  // 2. 이게 있어야 비동기 초기화가 가능합니다.
  WidgetsFlutterBinding.ensureInitialized();

  // 3. 1순위(사무실 PC api.hancum.com)가 이 앱의 API를 실제로 제공하는지
  //    확인하고, 아니면 2순위(Render)로 시작합니다. 이후 실패 시 자동 전환과
  //    5분 주기 복구 확인은 ServerFailover가 맡습니다.
  await ServerFailover.instance.start();

  // 4. 앱 실행 전 Supabase를 먼저 연결합니다.
  await Supabase.initialize(url: supabaseUrl, publishableKey: supabaseKey);
  await MobileAds.instance.initialize();

  runApp(
    MultiProvider(
      providers: [
        ChangeNotifierProvider(create: (_) => AuthProvider()),
        ChangeNotifierProvider(create: (_) => BackgroundMusicController()),
      ],
      child: const MyApp(),
    ),
  );
}

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Insight Now Premium',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        scaffoldBackgroundColor: const Color(0xFF111318),
        fontFamily: 'Pretendard',
        // 앱 전체가 어두운 배경(#111827 계열)이라, 칩은 테마 기본값(밝은 바탕)을
        // 쓰지 않도록 여기서도 어두운 기본색을 지정합니다. 화면별로 색을 지정하지
        // 않은 칩이 흰 바탕 + 흰 글자로 보이던 문제를 막는 안전장치입니다.
        chipTheme: const ChipThemeData(
          backgroundColor: Color(0xFF1F2A3B),
          selectedColor: Color(0xFF33405A),
          disabledColor: Color(0xFF161F2C),
          secondarySelectedColor: Color(0xFF33405A),
          side: BorderSide(color: Color(0x33FFFFFF)),
          checkmarkColor: Color(0xFF101C2C),
          labelStyle: TextStyle(color: Colors.white, fontWeight: FontWeight.w700),
          secondaryLabelStyle: TextStyle(
            color: Colors.white,
            fontWeight: FontWeight.w700,
          ),
        ),
      ),
      home: const AuthWrapper(),
    );
  }
}
