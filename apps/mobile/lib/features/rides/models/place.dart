/// Known pickup and drop-off points for the prototype.
///
/// Phase 1 has no Google Maps integration, so the student picks from a curated
/// list of real coordinates instead of dropping a pin. The backend only ever
/// receives an address plus a latitude/longitude, which is exactly what a map
/// picker will send later — so replacing this list with a map requires no
/// backend or API change.
class Place {
  const Place({
    required this.label,
    required this.latitude,
    required this.longitude,
  });

  final String label;
  final String latitude;
  final String longitude;

  @override
  bool operator ==(Object other) =>
      other is Place &&
      other.label == label &&
      other.latitude == latitude &&
      other.longitude == longitude;

  @override
  int get hashCode => Object.hash(label, latitude, longitude);
}

/// Campus and city locations around Manipal University Jaipur.
const List<Place> knownPlaces = [
  Place(
    label: 'MUJ — Main Gate',
    latitude: '26.843100',
    longitude: '75.565100',
  ),
  Place(
    label: 'MUJ — Hostel Block',
    latitude: '26.840500',
    longitude: '75.562300',
  ),
  Place(
    label: 'Vaishali Nagar',
    latitude: '26.909700',
    longitude: '75.742500',
  ),
  Place(
    label: 'Jaipur Railway Station',
    latitude: '26.919700',
    longitude: '75.788700',
  ),
  Place(
    label: 'Jaipur Airport (JAI)',
    latitude: '26.824200',
    longitude: '75.812200',
  ),
  Place(
    label: 'World Trade Park, Malviya Nagar',
    latitude: '26.855400',
    longitude: '75.806900',
  ),
  Place(
    label: 'Mansarovar',
    latitude: '26.851100',
    longitude: '75.762400',
  ),
  Place(
    label: 'Chandpole Bazaar',
    latitude: '26.926600',
    longitude: '75.808300',
  ),
];
