import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';

import '../../app/theme.dart';
import '../../core/security/file_guard.dart';
import '../../core/security/secure_screen.dart';
import '../../core/security/validators.dart';
import '../../core/utils/format.dart';
import '../../core/widgets/buttons.dart';
import '../../core/widgets/common.dart';
import '../../core/widgets/inputs.dart';
import '../../core/widgets/media.dart';
import '../../core/widgets/selectors.dart';
import '../../data/repositories.dart';
import '../../domain/models.dart';
import '../../domain/property_draft.dart';
import '../properties/filters_sheet.dart';
import '../properties/property_providers.dart';
import 'listing_providers.dart';

/// Loads the listing first when editing, then shows the wizard.
class PostPropertyScreen extends ConsumerWidget {
  const PostPropertyScreen({super.key, this.editId});
  final String? editId;
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (editId == null) return const _Wizard(initial: PropertyDraft());
    return Scaffold(
      body: AsyncBody<Property>(
        value: ref.watch(propertyProvider(editId!)),
        onRetry: () => ref.invalidate(propertyProvider(editId!)),
        data: (p) => _Wizard(initial: PropertyDraft.fromProperty(p)),
      ),
    );
  }
}

class _Wizard extends ConsumerStatefulWidget {
  const _Wizard({required this.initial});
  final PropertyDraft initial;
  @override
  ConsumerState<_Wizard> createState() => _WizardState();
}

class _WizardState extends ConsumerState<_Wizard> {
  late PropertyDraft d = widget.initial;
  int step = 1;
  final _form2 = GlobalKey<FormState>();
  final _form3 = GlobalKey<FormState>();
  final _picker = ImagePicker();
  final _idempotencyKey = newIdempotencyKey();
  PaymentChannel _channel = PaymentChannel.jazzcash;
  bool _busy = false;
  bool _done = false;

  bool get _editing => d.editingId != null;

  void _set(PropertyDraft next) => setState(() => d = next);

  void _back() {
    if (step > 1) {
      setState(() => step--);
    } else {
      context.pop();
    }
  }

  void _next() {
    if (step == 2 && !_form2.currentState!.validate()) return;
    setState(() => step++);
  }

  Future<void> _addPhotos() async {
    final room = FileGuard.maxPhotos - d.photoCount;
    if (room <= 0) return showToast(context, 'You can add up to ${FileGuard.maxPhotos} photos');
    try {
      final picked = await _picker.pickMultiImage(imageQuality: 85, maxWidth: 2048, limit: room > 1 ? room : null);
      final ok = <XFile>[];
      for (final f in picked.take(room)) {
        ok.add(await FileGuard.image(f));
      }
      _set(d.copyWith(newPhotos: [...d.newPhotos, ...ok]));
    } on FileRejected catch (e) {
      if (mounted) showToast(context, e.message);
    } catch (_) {
      if (mounted) showToast(context, 'Could not open your photos');
    }
  }

  Future<void> _addVideo() async {
    try {
      final f = await _picker.pickVideo(source: ImageSource.gallery, maxDuration: const Duration(seconds: 90));
      if (f == null) return;
      final ok = await FileGuard.video(f);
      _set(d.copyWith(video: () => ok, existingVideo: () => null));
    } on FileRejected catch (e) {
      if (mounted) showToast(context, e.message);
    } catch (_) {
      if (mounted) showToast(context, 'Could not open your videos');
    }
  }

  Future<void> _submit(ListingQuote? quote) async {
    if (!_form3.currentState!.validate()) return;
    if (d.photoCount < 3) return showToast(context, 'Add at least 3 photos');
    setState(() => _busy = true);
    try {
      final saved = await ref.read(propertyRepositoryProvider).save(d, idempotencyKey: _idempotencyKey, channel: _channel);
      ref.invalidate(myListingsProvider);
      if (saved.payment != null) await ref.read(checkoutProvider).complete(saved.payment!);
      ref.invalidate(myListingsProvider);
      if (_editing) ref.invalidate(propertyProvider(d.editingId!));
      if (mounted) setState(() => _done = true);
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final quote = _editing ? null : ref.watch(listingQuoteProvider).valueOrNull;
    return PopScope(
      canPop: step == 1 || _done,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _back();
      },
      child: Scaffold(
        body: SafeArea(
          child: _done
              ? Center(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.all(16),
                    child: SuccessView(
                      title: _editing ? 'Changes submitted' : 'Listing submitted',
                      message: 'Your listing is Pending until it is approved. We will notify you.',
                      buttonLabel: 'Go to My properties',
                      onDone: () => context.go('/my-properties'),
                    ),
                  ),
                )
              : Column(
                  children: [
                    ScreenHeader(title: _editing ? 'Edit property' : 'Post property', onBack: _back, trailing: Text('Step $step of 3', style: Theme.of(context).textTheme.bodySmall)),
                    StepBar(step: step, total: 3),
                    Expanded(
                      child: SingleChildScrollView(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                        child: switch (step) {
                          1 => _step1(),
                          2 => _step2(),
                          _ => _step3(quote),
                        },
                      ),
                    ),
                    BottomBar(
                      child: step < 3
                          ? AppButton('Next', onPressed: _next)
                          : AppButton(
                              _editing ? 'Save and resubmit' : ((quote?.fee ?? 0) > 0 ? 'Pay ${pkr(quote!.fee)} and submit' : 'Submit for approval'),
                              loading: _busy,
                              onPressed: _editing || quote != null ? () => _submit(quote) : null,
                            ),
                    ),
                  ],
                ),
        ),
      ),
    );
  }

  Widget _step1() {
    final types = PropertyType.of(d.category);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const FieldLabel('Category'),
        ChoiceChips<Category>(
          options: Category.values,
          selected: d.category,
          labelOf: (c) => c == Category.residential ? 'Residential' : 'Commercial',
          onSelected: (c) => _set(d.copyWith(type: PropertyType.of(c).first)),
        ),
        const FieldLabel('Property type'),
        ChoiceChips<PropertyType>(options: types, selected: d.type, labelOf: (t) => t.label, onSelected: (t) => _set(d.copyWith(type: t))),
        if (d.type == PropertyType.house) ...[
          const FieldLabel('Renting out'),
          ChoiceChips<RentMode>(options: RentMode.values, selected: d.rentMode, labelOf: (m) => m == RentMode.whole ? 'Whole house' : 'One portion', onSelected: (m) => _set(d.copyWith(rentMode: m))),
          FieldRow([
            AppDropdown<int>(label: 'Portions in house', value: d.portionsInHouse, items: const [1, 2, 3], onChanged: (v) => _set(d.copyWith(portionsInHouse: v))),
            AppDropdown<int>(label: 'Storeys', value: d.storeys, items: const [1, 2, 3], onChanged: (v) => _set(d.copyWith(storeys: v))),
          ]),
          if (d.rentMode == RentMode.portion)
            AppDropdown<String>(label: 'Which portion', value: d.portionLabel, items: const ['Lower portion', 'Upper portion', 'Middle portion'], onChanged: (v) => _set(d.copyWith(portionLabel: v))),
        ],
        if (d.type == PropertyType.hostelRoom)
          AppDropdown<String>(label: 'Room type', value: d.roomType, items: const ['Single room', 'Shared room'], onChanged: (v) => _set(d.copyWith(roomType: v))),
        if (d.type == PropertyType.shop)
          AppDropdown<String>(label: 'Floor / market level', value: d.floorLevel, items: const ['Ground floor', 'First floor', 'Basement'], onChanged: (v) => _set(d.copyWith(floorLevel: v))),
      ],
    );
  }

  Widget _step2() {
    final residential = d.category == Category.residential;
    return Form(
      key: _form2,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          FieldRow([
            AppTextField(label: 'City', initialValue: d.city, maxLength: 40, validator: (v) => Validators.required(v, label: 'City', max: 40), onChanged: (v) => d = d.copyWith(city: Validators.clean(v))),
            AppTextField(label: 'Area', initialValue: d.area, maxLength: 60, validator: (v) => Validators.required(v, label: 'Area', max: 60), onChanged: (v) => d = d.copyWith(area: Validators.clean(v))),
          ]),
          AppTextField(label: 'Society / address', initialValue: d.society, maxLength: 120, validator: (v) => Validators.optionalText(v, max: 120), onChanged: (v) => d = d.copyWith(society: Validators.clean(v))),
          FieldRow([
            AppTextField(label: 'Area size', initialValue: d.sizeValue, maxLength: 8, keyboardType: const TextInputType.numberWithOptions(decimal: true), validator: (v) => Validators.positiveNumber(v, label: 'size'), onChanged: (v) => d = d.copyWith(sizeValue: v.trim())),
            AppDropdown<SizeUnit>(label: 'Unit', value: d.unit, items: SizeUnit.values, itemLabel: (u) => u.label, onChanged: (u) => _set(d.copyWith(unit: u))),
          ]),
          if (residential)
            FieldRow([
              if (d.type != PropertyType.hostelRoom)
                AppTextField(label: 'Bedrooms', initialValue: d.bedrooms, digitsOnly: true, maxLength: 2, keyboardType: TextInputType.number, validator: (v) => Validators.smallInt(v, min: 1, max: 20, label: 'Bedrooms'), onChanged: (v) => d = d.copyWith(bedrooms: v)),
              AppTextField(label: 'Bathrooms', initialValue: d.bathrooms, digitsOnly: true, maxLength: 2, keyboardType: TextInputType.number, validator: (v) => Validators.smallInt(v, min: 0, max: 20, label: 'Bathrooms'), onChanged: (v) => d = d.copyWith(bathrooms: v)),
            ]),
          if (d.type == PropertyType.flat)
            AppTextField(label: 'Floor number', initialValue: d.floorNumber, digitsOnly: true, maxLength: 3, keyboardType: TextInputType.number, validator: (v) => Validators.smallInt(v, max: 200, label: 'Floor'), onChanged: (v) => d = d.copyWith(floorNumber: v)),
          FieldRow([
            if (residential) AppDropdown<Furnishing>(label: 'Furnished', value: d.furnishing, items: Furnishing.values, itemLabel: furnishingLabel, onChanged: (v) => _set(d.copyWith(furnishing: v))),
            AppDropdown<bool>(label: 'Parking', value: d.parking, items: const [true, false], itemLabel: (b) => b ? 'Yes' : 'No', onChanged: (v) => _set(d.copyWith(parking: v))),
          ]),
          AppTextField(label: 'Description', initialValue: d.description, maxLength: 1500, maxLines: 5, validator: (v) => Validators.required(v, label: 'Description', max: 1500), onChanged: (v) => d = d.copyWith(description: v)),
        ],
      ),
    );
  }

  Widget _step3(ListingQuote? quote) {
    final t = Theme.of(context).textTheme;
    final tiles = <Widget>[
      for (var i = 0; i < d.existingPhotos.length; i++)
        _PhotoTile(src: d.existingPhotos[i], onRemove: () => _set(d.copyWith(existingPhotos: [...d.existingPhotos]..removeAt(i)))),
      for (var i = 0; i < d.newPhotos.length; i++)
        _PhotoTile(src: d.newPhotos[i].path, onRemove: () => _set(d.copyWith(newPhotos: [...d.newPhotos]..removeAt(i)))),
      if (d.photoCount < FileGuard.maxPhotos)
        Semantics(
          button: true,
          label: 'Add photos',
          child: InkWell(
            onTap: _addPhotos,
            borderRadius: BorderRadius.circular(10),
            child: Container(
              decoration: BoxDecoration(borderRadius: BorderRadius.circular(10), border: Border.all(color: const Color(0xFF999999), width: 2)),
              child: const Column(mainAxisAlignment: MainAxisAlignment.center, children: [Icon(Icons.add_a_photo_outlined), Text('Add', style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700))]),
            ),
          ),
        ),
    ];
    final content = Form(
      key: _form3,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [const Expanded(child: FieldLabel('Photos (3 to 10)')), Text('${d.photoCount} / ${FileGuard.maxPhotos}', style: t.bodySmall)]),
          GridView.count(crossAxisCount: 4, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(), mainAxisSpacing: 8, crossAxisSpacing: 8, children: tiles),
          const FieldLabel('Video (optional, max 90 s)'),
          if (d.hasVideo)
            Row(children: [
              Expanded(child: AppVideo(d.video?.path ?? d.existingVideo!, height: 120)),
              const SizedBox(width: 8),
              Column(children: [
                AppButton.secondary('Replace', small: true, expand: false, onPressed: _addVideo),
                const Gap(6),
                AppButton.secondary('Remove', small: true, expand: false, onPressed: () => _set(d.copyWith(video: () => null, existingVideo: () => null))),
              ],),
            ],)
          else
            AppButton.secondary('Add video', icon: Icons.video_call_outlined, onPressed: _addVideo),
          FieldRow([
            AppTextField(label: 'Monthly rent (PKR)', initialValue: d.rent, digitsOnly: true, maxLength: 8, keyboardType: TextInputType.number, validator: (v) => Validators.money(v, label: 'Rent'), onChanged: (v) => d = d.copyWith(rent: v)),
            AppDropdown<bool>(label: 'Show my phone', value: d.showPhone, items: const [true, false], itemLabel: (b) => b ? 'Yes' : 'No, chat only', onChanged: (v) => _set(d.copyWith(showPhone: v))),
          ]),
          if (!_editing) ...[
            const Gap(14),
            if (quote == null)
              const LoadingView()
            else if (quote.fee > 0)
              AppCard(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(children: [Expanded(child: Text('Listing fee', style: t.titleSmall)), Text(pkr(quote.fee), style: t.titleMedium)]),
                  Text('Your free listing is already used.', style: t.bodySmall),
                  const Gap(8),
                  RadioList<PaymentChannel>(options: PaymentChannel.values, selected: _channel, labelOf: (c) => c.label, onSelected: (c) => setState(() => _channel = c)),
                ],),
              )
            else
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(color: AppColors.cream, borderRadius: BorderRadius.circular(12)),
                child: const Text('This listing is free.', style: TextStyle(fontWeight: FontWeight.w700)),
              ),
          ],
          const Gap(10),
          Text('After you submit, your listing is reviewed before it appears in search.', style: t.bodySmall),
        ],
      ),
    );
    return _editing ? content : SecureScreen(child: content);
  }
}

class _PhotoTile extends StatelessWidget {
  const _PhotoTile({required this.src, required this.onRemove});
  final String src;
  final VoidCallback onRemove;
  @override
  Widget build(BuildContext context) => Stack(
        fit: StackFit.expand,
        children: [
          Container(decoration: BoxDecoration(borderRadius: BorderRadius.circular(10), border: Border.all(color: AppColors.ink, width: 2)), child: AppImage(src, radius: 8)),
          Positioned(
            right: 2,
            top: 2,
            child: Material(
              color: Colors.white,
              shape: const CircleBorder(),
              child: InkWell(customBorder: const CircleBorder(), onTap: onRemove, child: const Padding(padding: EdgeInsets.all(3), child: Icon(Icons.close_rounded, size: 14, semanticLabel: 'Remove photo'))),
            ),
          ),
        ],
      );
}
