import 'package:flutter_test/flutter_test.dart';
import 'package:ai_research_assistant/main.dart';

void main() {
  testWidgets('research assistant home screen renders', (tester) async {
    await tester.pumpWidget(const ResearchAssistantApp());

    expect(find.text('AI Research Assistant'), findsOneWidget);
    expect(find.text('Research Topic / Query'), findsOneWidget);
    expect(find.text('Run Autonomous Research'), findsOneWidget);
  });

  testWidgets('device compatibility screen opens from the research home screen',
      (tester) async {
    await tester.pumpWidget(const ResearchAssistantApp());
    await tester.tap(find.byTooltip('Device compatibility'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));

    expect(find.text('Device compatibility'), findsOneWidget);
    expect(
      find.textContaining(
          'Check this computer before installing local AI components.'),
      findsOneWidget,
    );
    expect(find.textContaining('Stage A'), findsOneWidget);
  });
}
