import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../auth_provider.dart';
import '../constants/api_constants.dart';
import '../services/api_http.dart';

/// 회원가입 화면.
///
/// `LoginScreen`이 이 화면을 import하고 있었지만 파일이 저장소에 없어서
/// Flutter 빌드 자체가 실패하던 상태였습니다. 서버의 `/api/auth/register`
/// (email, password, nickname) 규격에 맞춰 복구했습니다.
class RegisterScreen extends StatefulWidget {
  const RegisterScreen({super.key});

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final TextEditingController _emailController = TextEditingController();
  final TextEditingController _nicknameController = TextEditingController();
  final TextEditingController _passwordController = TextEditingController();
  final TextEditingController _confirmController = TextEditingController();
  bool _isSubmitting = false;
  bool _obscure = true;

  @override
  void dispose() {
    _emailController.dispose();
    _nicknameController.dispose();
    _passwordController.dispose();
    _confirmController.dispose();
    super.dispose();
  }

  String? _validate() {
    final email = _emailController.text.trim();
    final nickname = _nicknameController.text.trim();
    final password = _passwordController.text;
    if (email.isEmpty || password.isEmpty || nickname.isEmpty) {
      return '이메일, 닉네임, 비밀번호를 모두 입력해주세요.';
    }
    if (!email.contains('@') || !email.contains('.')) {
      return '이메일 형식을 확인해주세요.';
    }
    if (nickname.length < 2) {
      return '닉네임은 2자 이상 입력해주세요.';
    }
    if (password.length < 6) {
      return '비밀번호는 6자 이상으로 만들어주세요.';
    }
    if (password != _confirmController.text) {
      return '비밀번호 확인이 일치하지 않습니다.';
    }
    return null;
  }

  Future<void> _handleRegister() async {
    if (_isSubmitting) return;
    final problem = _validate();
    if (problem != null) {
      _showDialog('입력 확인', problem);
      return;
    }

    setState(() => _isSubmitting = true);
    try {
      final response = await ApiHttp
          .post(
            Uri.parse(ApiConstants.registerEndpoint),
            headers: const {'Content-Type': 'application/json'},
            body: jsonEncode({
              'email': _emailController.text.trim(),
              'password': _passwordController.text,
              'nickname': _nicknameController.text.trim(),
            }),
          )
          .timeout(const Duration(seconds: 20));

      if (response.statusCode >= 300) {
        throw Exception(_errorMessage(response.body));
      }

      // 가입 직후 바로 로그인해서 앱으로 들어갑니다.
      if (!mounted) return;
      await context.read<AuthProvider>().login(
        _emailController.text.trim(),
        _passwordController.text,
      );
      // 메인 화면까지 돌아갑니다. (회원가입 화면은 로그인 화면 위에 열립니다.)
      if (mounted) {
        Navigator.of(context).popUntil((route) => route.isFirst);
      }
    } catch (error) {
      if (mounted) {
        _showDialog('회원가입 실패', _cleanError(error));
      }
    } finally {
      if (mounted) setState(() => _isSubmitting = false);
    }
  }

  String _cleanError(Object error) {
    final text = error.toString().replaceFirst('Exception: ', '');
    if (text.contains('SocketException') || text.contains('TimeoutException')) {
      return '서버에 연결하지 못했습니다. 잠시 후 다시 시도해주세요.';
    }
    return text.isEmpty ? '잠시 후 다시 시도해주세요.' : text;
  }

  String _errorMessage(String body) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map && decoded['detail'] != null) {
        final detail = decoded['detail'];
        if (detail is String) return detail;
        if (detail is List && detail.isNotEmpty) {
          final first = detail.first;
          if (first is Map && first['msg'] != null) return first['msg'].toString();
        }
      }
    } catch (_) {
      // 형식이 다른 오류 응답은 기본 문구로 안내합니다.
    }
    return '회원가입에 실패했습니다. 이미 가입된 이메일인지 확인해주세요.';
  }

  void _showDialog(String title, String message) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: const Text('확인'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      resizeToAvoidBottomInset: true,
      backgroundColor: const Color(0xFF071827),
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        foregroundColor: Colors.white,
        title: const Text(
          '회원가입',
          style: TextStyle(fontWeight: FontWeight.w900),
        ),
      ),
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(24, 8, 24, 32),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 430),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Text(
                    '인사이트나우 계정 만들기',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 22,
                      fontWeight: FontWeight.w900,
                    ),
                  ),
                  const SizedBox(height: 6),
                  const Text(
                    '시장 인사이트와 포인트 놀이터를 함께 이용하세요.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Colors.white60, fontSize: 12),
                  ),
                  const SizedBox(height: 22),
                  _field(
                    controller: _emailController,
                    label: '이메일',
                    hint: 'you@example.com',
                    keyboardType: TextInputType.emailAddress,
                  ),
                  const SizedBox(height: 12),
                  _field(
                    controller: _nicknameController,
                    label: '닉네임',
                    hint: '커뮤니티에서 보일 이름',
                  ),
                  const SizedBox(height: 12),
                  _field(
                    controller: _passwordController,
                    label: '비밀번호',
                    hint: '6자 이상',
                    obscure: _obscure,
                    suffix: IconButton(
                      onPressed: () => setState(() => _obscure = !_obscure),
                      icon: Icon(
                        _obscure ? Icons.visibility_off : Icons.visibility,
                        color: Colors.white54,
                        size: 20,
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                  _field(
                    controller: _confirmController,
                    label: '비밀번호 확인',
                    hint: '한 번 더 입력',
                    obscure: _obscure,
                  ),
                  const SizedBox(height: 22),
                  SizedBox(
                    height: 52,
                    child: FilledButton(
                      onPressed: _isSubmitting ? null : _handleRegister,
                      style: FilledButton.styleFrom(
                        backgroundColor: const Color(0xFF4FD1C5),
                        foregroundColor: const Color(0xFF04202A),
                      ),
                      child: _isSubmitting
                          ? const SizedBox(
                              width: 22,
                              height: 22,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: Color(0xFF04202A),
                              ),
                            )
                          : const Text(
                              '가입하고 시작하기',
                              style: TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w900,
                              ),
                            ),
                    ),
                  ),
                  const SizedBox(height: 10),
                  TextButton(
                    onPressed: _isSubmitting
                        ? null
                        : () => Navigator.of(context).pop(),
                    child: const Text(
                      '이미 계정이 있으신가요? 로그인',
                      style: TextStyle(color: Colors.white70),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _field({
    required TextEditingController controller,
    required String label,
    String? hint,
    bool obscure = false,
    TextInputType? keyboardType,
    Widget? suffix,
  }) {
    return TextField(
      controller: controller,
      obscureText: obscure,
      keyboardType: keyboardType,
      style: const TextStyle(color: Colors.white),
      decoration: InputDecoration(
        labelText: label,
        hintText: hint,
        hintStyle: const TextStyle(color: Colors.white38),
        labelStyle: const TextStyle(color: Colors.white70),
        filled: true,
        fillColor: Colors.white.withValues(alpha: 0.06),
        suffixIcon: suffix,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: Colors.white.withValues(alpha: 0.15)),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: Colors.white.withValues(alpha: 0.15)),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: const BorderSide(color: Color(0xFF4FD1C5)),
        ),
      ),
    );
  }
}
