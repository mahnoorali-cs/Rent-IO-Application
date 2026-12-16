import 'package:flutter_test/flutter_test.dart';
import 'package:rent_io/core/security/validators.dart';
import 'package:rent_io/domain/models.dart';

void main() {
  group('phone', () {
    test('normalises Pakistani mobile formats', () {
      expect(Validators.normalizePkPhone('0300 1234567'), '+923001234567');
      expect(Validators.normalizePkPhone('+92 300-1234567'), '+923001234567');
      expect(Validators.normalizePkPhone('3001234567'), '+923001234567');
    });
    test('rejects landlines and junk', () {
      expect(Validators.normalizePkPhone('042 35761234'), isNull);
      expect(Validators.normalizePkPhone('+1 555 1234567'), isNull);
      expect(Validators.normalizePkPhone(''), isNull);
    });
  });

  test('name allows Urdu and English letters only', () {
    expect(Validators.name('Sara Khan'), isNull);
    expect(Validators.name('سارہ خان'), isNull);
    expect(Validators.name('<script>'), isNotNull);
    expect(Validators.name('A'), isNotNull);
  });

  test('clean strips bidi overrides used for spoofing', () {
    expect(Validators.clean(' 0300‮1234 '), '03001234');
  });

  test('ids used in URLs are restricted', () {
    expect(Validators.isSafeId('p_h1'), isTrue);
    expect(Validators.isSafeId('../admin'), isFalse);
    expect(Validators.isSafeId('1?x=1'), isFalse);
    expect(Validators.isSafeId(null), isFalse);
  });

  test('money range', () {
    expect(Validators.money('38000'), isNull);
    expect(Validators.money('10'), isNotNull);
    expect(Validators.money('abc'), isNotNull);
  });

  test('size filters convert to square feet', () {
    const f = SearchFilters(sizeMin: 5, unit: SizeUnit.marla);
    expect(f.toQuery(1)['size_min_sqft'], 1125);
  });
}
