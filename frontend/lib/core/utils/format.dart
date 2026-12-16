import 'package:intl/intl.dart';

final _pkr = NumberFormat.decimalPattern('en_PK');

String pkr(num value) => 'PKR ${_pkr.format(value)}';
String number(num value) => _pkr.format(value);
String monthYear(DateTime d) => DateFormat('MMM yyyy').format(d);
String shortMonth(DateTime d) => DateFormat('MMM').format(d);
String dayMonth(DateTime d) => DateFormat('EEE d MMM').format(d);
String dayMonthTime(DateTime d) => DateFormat('EEE d MMM, h:mm a').format(d);
String timeAgo(DateTime d) {
  final diff = DateTime.now().difference(d);
  if (diff.inMinutes < 1) return 'now';
  if (diff.inMinutes < 60) return '${diff.inMinutes}m';
  if (diff.inHours < 24) return '${diff.inHours}h';
  return '${diff.inDays}d';
}

/// Shows only the last 3 digits: +92 3•• ••••567.
String maskPhone(String phone) {
  if (phone.length < 6) return '•••';
  return '${phone.substring(0, 4)}•• ••••${phone.substring(phone.length - 3)}';
}

String maskEmail(String email) {
  final at = email.indexOf('@');
  if (at < 2) return '•••${email.substring(at < 0 ? 0 : at)}';
  return '${email[0]}•••${email.substring(at - 1)}';
}
