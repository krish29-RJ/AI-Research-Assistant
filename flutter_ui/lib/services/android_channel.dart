import 'package:flutter/services.dart';

class AndroidAiChannel {
  static const MethodChannel _channel = MethodChannel('com.research.agent/ai');

  /// Invokes on-device SLM execution via Android NPU/GPU platform bridge.
  static Future<String> runOnDeviceLLM({
    required String prompt,
    String model = 'gemma-2b-it-gpu-int4.bin',
    int maxTokens = 512,
    double temperature = 0.2,
  }) async {
    try {
      final String result = await _channel.invokeMethod('runOnDeviceLLM', {
        'prompt': prompt,
        'model': model,
        'maxTokens': maxTokens,
        'temperature': temperature,
      });
      return result;
    } on PlatformException catch (e) {
      return 'On-device execution error: ${e.message}';
    } on MissingPluginException {
      // Fallback message when running on desktop macOS or testing environment
      return 'Platform Channel com.research.agent/ai: Simulated edge response for prompt: "$prompt"';
    }
  }
}
