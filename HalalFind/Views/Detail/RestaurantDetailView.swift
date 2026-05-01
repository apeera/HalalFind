import SwiftUI
import MapKit

struct RestaurantDetailView: View {
    let restaurant: Restaurant
    @Environment(RestaurantStore.self) private var store
    @State private var showReportSheet = false
    @State private var reportReason = ""
    @State private var showReportConfirmation = false

    private var statusColor: Color {
        switch restaurant.halalStatus {
        case .fullyHalal: .green
        case .partialHalal: .orange
        case .unverified: .gray
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                // Header
                mapThumbnail
                    .frame(height: 180)
                    .clipped()

                VStack(alignment: .leading, spacing: 20) {
                    // Status badge
                    statusSection

                    Divider()

                    // Details
                    detailsSection

                    // Halal dishes (if partial)
                    if !restaurant.halalDishes.isEmpty {
                        Divider()
                        halalDishesSection
                    }

                    // Notes
                    if let notes = restaurant.notes, !notes.isEmpty {
                        Divider()
                        notesSection(notes)
                    }

                    // Tags
                    Divider()
                    tagsSection

                    Divider()
                    actionsSection
                }
                .padding()
            }
        }
        .navigationTitle(restaurant.name)
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $showReportSheet) {
            reportSheet
        }
    }

    private var mapThumbnail: some View {
        Map(initialPosition: .region(MKCoordinateRegion(
            center: restaurant.coordinate,
            span: MKCoordinateSpan(latitudeDelta: 0.01, longitudeDelta: 0.01)
        ))) {
            Annotation(restaurant.name, coordinate: restaurant.coordinate) {
                RestaurantAnnotationView(restaurant: restaurant, isSelected: true)
            }
        }
        .disabled(true)
    }

    private var statusSection: some View {
        HStack {
            VStack(alignment: .leading, spacing: 6) {
                Text(restaurant.name)
                    .font(.title2)
                    .fontWeight(.bold)

                HStack(spacing: 8) {
                    Label(restaurant.halalStatus.displayName, systemImage: "checkmark.seal.fill")
                        .font(.subheadline)
                        .fontWeight(.semibold)
                        .foregroundStyle(statusColor)

                    if let cert = restaurant.certificationType {
                        Text("·")
                            .foregroundStyle(.secondary)
                        Text(cert.displayName)
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                }
            }
            Spacer()
            Text(restaurant.halalStatus.emoji)
                .font(.system(size: 44))
        }
    }

    private var detailsSection: some View {
        VStack(spacing: 12) {
            if let phone = restaurant.phone {
                DetailRow(icon: "phone.fill", color: .green) {
                    Button(phone) {
                        if let url = URL(string: "tel:\(phone.filter { $0.isNumber })") {
                            UIApplication.shared.open(url)
                        }
                    }
                    .foregroundStyle(.green)
                }
            }

            DetailRow(icon: "mappin.and.ellipse", color: .red) {
                Button(restaurant.address) {
                    openInMaps()
                }
                .foregroundStyle(.primary)
                .multilineTextAlignment(.leading)
            }

            if let website = restaurant.website {
                DetailRow(icon: "globe", color: .blue) {
                    Link(website, destination: URL(string: website)!)
                        .foregroundStyle(.blue)
                        .lineLimit(1)
                }
            }

            if let price = restaurant.priceRange {
                DetailRow(icon: "dollarsign.circle.fill", color: .purple) {
                    Text(price.rawValue + " · " + priceLabel(price))
                        .foregroundStyle(.primary)
                }
            }
        }
    }

    private var halalDishesSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("Halal Dishes", systemImage: "fork.knife")
                .font(.headline)
            ForEach(restaurant.halalDishes, id: \.self) { dish in
                HStack(spacing: 8) {
                    Circle()
                        .fill(.green)
                        .frame(width: 6, height: 6)
                    Text(dish)
                        .font(.subheadline)
                }
            }
        }
    }

    private func notesSection(_ notes: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label("Notes", systemImage: "info.circle.fill")
                .font(.headline)
            Text(notes)
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
    }

    private var tagsSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("Details", systemImage: "tag.fill")
                .font(.headline)

            FlowLayout(spacing: 8) {
                if restaurant.alcoholServed {
                    TagView(text: "Alcohol Served", color: .orange)
                } else {
                    TagView(text: "No Alcohol", color: .green)
                }
                if restaurant.sharedKitchen {
                    TagView(text: "Shared Kitchen", color: .orange)
                } else {
                    TagView(text: "Dedicated Kitchen", color: .green)
                }
                if let cuisine = restaurant.cuisineType {
                    TagView(text: cuisine, color: .blue)
                }
                if let source = restaurant.verifiedBy {
                    TagView(text: "Verified: \(source.rawValue.replacingOccurrences(of: "_", with: " ").capitalized)", color: .purple)
                }
                if restaurant.confidenceScore < 0.8 {
                    TagView(text: "Lower Confidence", color: .gray)
                }
            }
        }
    }

    private var actionsSection: some View {
        VStack(spacing: 12) {
            Button {
                openInMaps()
            } label: {
                Label("Open in Maps", systemImage: "map.fill")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .tint(.green)

            Button(role: .destructive) {
                showReportSheet = true
            } label: {
                Label("Report Incorrect Info", systemImage: "flag")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .tint(.red)
        }
    }

    private var reportSheet: some View {
        NavigationStack {
            Form {
                Section("Why is this information incorrect?") {
                    TextField("Describe the issue...", text: $reportReason, axis: .vertical)
                        .lineLimit(4...8)
                }
            }
            .navigationTitle("Report an Issue")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { showReportSheet = false }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Submit") {
                        Task {
                            try? await store.report(restaurant: restaurant, reason: reportReason)
                            showReportSheet = false
                            showReportConfirmation = true
                        }
                    }
                    .disabled(reportReason.isEmpty)
                }
            }
        }
    }

    private func openInMaps() {
        let q = restaurant.address.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
        if let url = URL(string: "maps://?q=\(q)") {
            UIApplication.shared.open(url)
        }
    }

    private func priceLabel(_ price: PriceRange) -> String {
        switch price {
        case .budget: "Budget"
        case .moderate: "Moderate"
        case .upscale: "Upscale"
        case .fine: "Fine Dining"
        }
    }
}

struct DetailRow<Content: View>: View {
    let icon: String
    let color: Color
    @ViewBuilder let content: Content

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: icon)
                .foregroundStyle(color)
                .frame(width: 20)
            content
            Spacer()
        }
    }
}

struct TagView: View {
    let text: String
    let color: Color

    var body: some View {
        Text(text)
            .font(.caption)
            .fontWeight(.medium)
            .foregroundStyle(color)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(color.opacity(0.1), in: Capsule())
    }
}

struct FlowLayout: Layout {
    var spacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = computeRows(proposal: proposal, subviews: subviews)
        return CGSize(
            width: proposal.width ?? 0,
            height: rows.map { $0.map { $0.size.height }.max() ?? 0 }.reduce(0) { $0 + $1 + spacing }
        )
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let rows = computeRows(proposal: proposal, subviews: subviews)
        var y = bounds.minY
        for row in rows {
            var x = bounds.minX
            let rowHeight = row.map { $0.size.height }.max() ?? 0
            for item in row {
                item.view.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(item.size))
                x += item.size.width + spacing
            }
            y += rowHeight + spacing
        }
    }

    private func computeRows(proposal: ProposedViewSize, subviews: Subviews) -> [[(view: LayoutSubview, size: CGSize)]] {
        let maxWidth = proposal.width ?? 0
        var rows: [[(view: LayoutSubview, size: CGSize)]] = [[]]
        var currentWidth: CGFloat = 0

        for view in subviews {
            let size = view.sizeThatFits(ProposedViewSize(width: maxWidth, height: nil))
            if currentWidth + size.width + spacing > maxWidth, !rows.last!.isEmpty {
                rows.append([])
                currentWidth = 0
            }
            rows[rows.count - 1].append((view: view, size: size))
            currentWidth += size.width + spacing
        }
        return rows
    }
}
