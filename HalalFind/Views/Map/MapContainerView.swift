import SwiftUI
import MapKit

struct MapContainerView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(LocationService.self) private var locationService
    @State private var selectedRestaurant: Restaurant?
    @State private var cameraPosition: MapCameraPosition = .region(
        MKCoordinateRegion(
            center: CLLocationCoordinate2D(latitude: 41.8781, longitude: -87.6298),
            span: MKCoordinateSpan(latitudeDelta: 0.15, longitudeDelta: 0.15)
        )
    )

    var body: some View {
        Map(position: $cameraPosition, selection: $selectedRestaurant) {
            ForEach(store.filteredRestaurants) { restaurant in
                Annotation(restaurant.name, coordinate: restaurant.coordinate, anchor: .bottom) {
                    RestaurantAnnotationView(restaurant: restaurant, isSelected: selectedRestaurant?.id == restaurant.id)
                        .onTapGesture { selectedRestaurant = restaurant }
                }
                .tag(restaurant)
            }
            UserAnnotation()
        }
        .mapControls {
            MapCompass()
            MapUserLocationButton()
            MapScaleView()
        }
        .onChange(of: locationService.userLocation) { _, location in
            if let location {
                withAnimation {
                    cameraPosition = .region(MKCoordinateRegion(
                        center: location.coordinate,
                        span: MKCoordinateSpan(latitudeDelta: 0.08, longitudeDelta: 0.08)
                    ))
                }
            }
        }
        .overlay(alignment: .bottom) {
            if let restaurant = selectedRestaurant {
                RestaurantCardView(restaurant: restaurant) {
                    selectedRestaurant = nil
                }
                .padding()
                .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.spring(), value: selectedRestaurant)
    }
}
