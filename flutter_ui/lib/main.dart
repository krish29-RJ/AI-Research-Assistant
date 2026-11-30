import 'package:flutter/material.dart';
import 'screens/home_screen.dart';

void main() {
  runApp(const ResearchAssistantApp());
}

class ResearchAssistantApp extends StatelessWidget {
  const ResearchAssistantApp({Key? key}) : super(key: key);

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'AI Research Assistant',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF1E3A8A),
          primary: const Color(0xFF1E3A8A),
        ),
        useMaterial3: true,
      ),
      home: const HomeScreen(),
    );
  }
}
