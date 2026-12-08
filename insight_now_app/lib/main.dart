import 'package:flutter/material.dart';
import 'package:google_mobile_ads/google_mobile_ads.dart';
import 'package:provider/provider.dart';

import 'package:supabase_flutter/supabase_flutter.dart'; // 1. 필수 추가
import 'auth_provider.dart';
import 'services/background_music_controller.dart';
import 'services/server_failover.dart';
import 'theme/app_theme.dart';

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
      // 오프화이트 배경 + 순백 카드 + 인디고 포인트의 라이트 톤.
      // 화면별 색 지정이 빠진 위젯도 같은 톤을 쓰도록 테마에서 한 번에 정합니다.
      theme: buildAppTheme(),
      themeMode: ThemeMode.light,
      home: const AuthWrapper(),
    );
  }
}
