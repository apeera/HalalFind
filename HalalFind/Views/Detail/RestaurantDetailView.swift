import SwiftUI
import MapKit

struct RestaurantDetailView: View {
    let restaurant: Restaurant
    @Environment(RestaurantStore.self) private var store
    @State private var showReportSheet = false
    @State private var reportReason = ""
    @State private var reportError: String?
    /// Branded verdict card for the share sheet, rendered once on appear.
    @State private var shareCard: Image?
    /// Drives the verdict-stamp moment: the seal presses in on appear.
    @State private var sealStamped = false

    private var statusColor: Color { restaurant.halalStatus.color }

    private var closedBanner: some View {
        Label("Permanently closed — kept in your saved list for reference", systemImage: "xmark.octagon")
            .font(.subheadline)
            .fontWeight(.semibold)
            .foregroundStyle(.red)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(12)
            .background(Color.red.opacity(0.1), in: RoundedRectangle(cornerRadius: 12))
            .accessibilityLabel("This restaurant is permanently closed")
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 0) {
                // Hero: the restaurant photo when we have one (map stays a tap
                // away via Directions/address); otherwise the mini map as before.
                if let photo = restaurant.photoURL, let url = URL(string: photo) {
                    // Overlay pattern: a wide photo under plain scaledToFill
                    // reports a layout width beyond the screen, stretching the
                    // whole page sideways (title/icons clipped at the edges).
                    // Color.clear owns the layout; the photo just paints it.
                    Color.clear
                        .frame(height: 220)
                        .overlay { heroPhoto(url) }
                        .clipped()
                } else {
                    mapThumbnail
                        .frame(height: 220)
                        .clipped()
                }

                VStack(spacing: 16) {
                    // Closed notice (a saved place that Google now reports as
                    // permanently closed). The verdict below stays — status is
                    // about the food, not whether the doors are open.
                    if !restaurant.isOpenForBusiness {
                        closedBanner
                            .padding(.horizontal, 16)
                            .padding(.top, 16)
                    }

                    // Identity card
                    identityCard
                        .padding(.horizontal, 16)
                        .padding(.top, restaurant.isOpenForBusiness ? 16 : 0)

                    // Quick action buttons
                    quickActions
                        .padding(.horizontal, 16)

                    // Info card
                    infoCard
                        .padding(.horizontal, 16)

                    // Halal dishes
                    if !restaurant.halalDishes.isEmpty {
                        halalDishesCard
                            .padding(.horizontal, 16)
                    }

                    // How we verified this (provenance / freshness)
                    ProvenanceCard(restaurant: restaurant)
                        .padding(.horizontal, 16)

                    // Tags
                    tagsCard
                        .padding(.horizontal, 16)

                    // Report
                    Button(role: .destructive) {
                        showReportSheet = true
                    } label: {
                        Label("Report Incorrect Info", systemImage: "flag")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                    .padding(.top, 4)
                    .padding(.bottom, 32)
                }
                .background(Color(.systemGroupedBackground))
            }
        }
        .ignoresSafeArea(edges: .top)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .navigationBarTrailing) {
                FavoriteButton(restaurant: restaurant)
            }
            ToolbarItem(placement: .navigationBarTrailing) {
                shareLink { Image(systemName: "square.and.arrow.up") }
            }
        }
        .sheet(isPresented: $showReportSheet) {
            reportSheet
        }
        .task {
            if shareCard == nil {
                shareCard = ShareCardView.rendered(for: restaurant)
            }
        }
    }

    // MARK: - Share

    /// One ShareLink used by both the toolbar and the quick-action row. When the
    /// branded card image is ready it ships the image (with the text as the
    /// message); until then it falls back to a plain-text share so the button is
    /// never dead.
    @ViewBuilder
    private func shareLink<Label: View>(@ViewBuilder label: () -> Label) -> some View {
        if let shareCard {
            ShareLink(
                item: shareCard,
                subject: Text(restaurant.name),
                message: Text(shareText),
                preview: SharePreview(restaurant.name, image: shareCard),
                label: label
            )
        } else {
            ShareLink(item: shareText, label: label)
        }
    }

    // MARK: - Hero photo

    private func heroPhoto(_ url: URL) -> some View {
        AsyncImage(url: url) { image in
            image.resizable().scaledToFill()
        } placeholder: {
            Rectangle().fill(statusColor.opacity(0.08))
                .overlay(ProgressView())
        }
        .overlay(alignment: .bottomTrailing) {
            if let attribution = restaurant.photoAttribution {
                Text(attribution)
                    .font(.system(size: 9))
                    .foregroundStyle(.white.opacity(0.85))
                    .padding(.horizontal, 6).padding(.vertical, 3)
                    .background(.black.opacity(0.35), in: Capsule())
                    .padding(8)
            }
        }
        .accessibilityHidden(true)  // decorative — never carries halal info
    }

    // MARK: - Map

    private var mapThumbnail: some View {
        Map(initialPosition: .region(MKCoordinateRegion(
            center: restaurant.coordinate,
            span: MKCoordinateSpan(latitudeDelta: 0.008, longitudeDelta: 0.008)
        ))) {
            Annotation(restaurant.name, coordinate: restaurant.coordinate) {
                RestaurantAnnotationView(restaurant: restaurant, isSelected: true)
            }
        }
        .disabled(true)
    }

    // MARK: - Identity card

    private var identityCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 6) {
                    Text(restaurant.name)
                        .font(.hfDisplay(.title2, .bold))
                        .fixedSize(horizontal: false, vertical: true)

                    HStack(spacing: 8) {
                        HStack(spacing: 5) {
                            Circle()
                                .fill(statusColor)
                                .frame(width: 8, height: 8)
                            Text(restaurant.halalStatus.displayName)
                                .font(.subheadline)
                                .fontWeight(.semibold)
                                .foregroundStyle(statusColor)
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 4)
                        .background(statusColor.opacity(0.12), in: Capsule())

                        if let cuisine = restaurant.cuisineType {
                            Text(cuisine)
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
                Spacer()
                // The signature moment: the verdict seal stamps in — scale
                // settles from oversized with a soft haptic tap. One beat,
                // only on the seal, never on destructive/red surfaces.
                StatusSeal(status: restaurant.halalStatus, size: HFMetrics.statusEmoji)
                    .scaleEffect(sealStamped ? 1.0 : 1.45)
                    .opacity(sealStamped ? 1 : 0)
                    .sensoryFeedback(.impact(weight: .medium), trigger: sealStamped)
                    .onAppear {
                        guard !sealStamped else { return }
                        withAnimation(.hfSpringPop.delay(0.15)) { sealStamped = true }
                    }
            }

            statusNote
        }
        .padding(16)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 16))
    }

    // MARK: - Quick actions

    // Only allow http/https website links. `restaurant.website` is community/
    // pipeline-sourced (untrusted) and `URL(string:)` would otherwise accept any
    // scheme (tel:, sms:, shortcuts://, a third-party app's custom scheme) and
    // launch it on tap. Gate every open on this scheme-checked URL.
    private var websiteURL: URL? {
        guard let website = restaurant.website,
              let url = URL(string: website),
              let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https"
        else { return nil }
        return url
    }

    private var quickActions: some View {
        HStack(spacing: 12) {
            if let phone = restaurant.phone {
                QuickActionButton(icon: "phone.fill", label: "Call", color: .hfHalal) {
                    if let url = URL(string: "tel:\(phone.filter { $0.isNumber })") {
                        UIApplication.shared.open(url)
                    }
                }
            }
            QuickActionButton(icon: "map.fill", label: "Directions", color: .blue) {
                openInMaps()
            }
            if let url = websiteURL {
                QuickActionButton(icon: "globe", label: "Website", color: .purple) {
                    UIApplication.shared.open(url)
                }
            }
            // Real ShareLink styled like the other quick actions — never a dead
            // button. Ships the branded verdict card once it's rendered.
            shareLink {
                VStack(spacing: 6) {
                    ZStack {
                        RoundedRectangle(cornerRadius: 12)
                            .fill(Color.gray.opacity(0.12))
                            .frame(width: 52, height: 52)
                        Image(systemName: "square.and.arrow.up")
                            .font(.system(size: 20))
                            .foregroundStyle(.gray)
                    }
                    Text("Share")
                        .font(.caption2)
                        .fontWeight(.medium)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(.plain)
        }
    }

    // Info card, hours, and dishes live in the private extension below
    // (keeps the struct body under SwiftLint's type_body_length).

    // MARK: - Tags

    private var tagsCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Details")
                .font(.headline)
                .padding(.horizontal, 16)
                .padding(.top, 14)

            FlowLayout(spacing: 8) {
                if restaurant.alcoholServed {
                    TagView(text: "Alcohol Served", color: .hfHidden)
                } else {
                    TagView(text: "No Alcohol", color: .hfHalal)
                }
                if restaurant.sharedKitchen {
                    TagView(text: "Shared Kitchen", color: .hfHidden)
                }
                // Verification source / confidence now live in ProvenanceCard.
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 14)
        }
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 16))
    }

    // MARK: - Report sheet

    private var reportSheet: some View {
        NavigationStack {
            Form {
                Section("Why is this information incorrect?") {
                    TextField("Describe the issue...", text: $reportReason, axis: .vertical)
                        .lineLimit(4...8)
                }
                if let reportError {
                    Section {
                        Text(reportError)
                            .font(.caption)
                            .foregroundStyle(.red)
                    }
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
                            do {
                                try await store.report(restaurant: restaurant, reason: reportReason)
                                reportError = nil
                                showReportSheet = false
                            } catch {
                                // Never dismiss as if it worked — a swallowed
                                // failure loses the data-quality signal AND
                                // lies to the user. (Duplicates within 24h are
                                // rejected server-side by the flood guard.)
                                reportError = "Couldn't send this report — it may be a duplicate of a recent one, or your connection dropped. Try again."
                            }
                        }
                    }
                    .disabled(reportReason.isEmpty)
                }
            }
        }
    }

    // MARK: - Status note (actionable hidden-halal / alcohol explainer)

    @ViewBuilder
    private var statusNote: some View {
        if restaurant.halalStatus == .partialHalal {
            StatusCallout(icon: "fork.knife", tint: .hfHidden, text: partialHalalText)
        } else if restaurant.halalStatus == .fullyHalal && restaurant.alcoholServed {
            StatusCallout(
                icon: "info.circle.fill",
                tint: .hfHalal,
                text: "All food here is halal. This spot also serves alcohol — shown "
                    + "separately, it doesn’t change the halal status."
            )
        }
    }

    private var partialHalalText: String {
        guard !restaurant.halalDishes.isEmpty else {
            return "Only some dishes here are halal — confirm with staff before ordering."
        }
        let items = restaurant.halalDishes.prefix(2).joined(separator: ", ")
        return "Only some dishes here are halal. Ask for: \(items). Confirm with staff before ordering."
    }

    // MARK: - Helpers

    private var shareText: String {
        var parts = ["\(restaurant.name) — \(restaurant.halalStatus.displayName)"]
        if !restaurant.halalDishes.isEmpty {
            parts.append("Halal dishes: \(restaurant.halalDishes.joined(separator: ", "))")
        }
        parts.append(restaurant.address)
        parts.append("Found on Bismillah Eats")
        return parts.joined(separator: "\n")
    }

    private func openInMaps() {
        let encoded = restaurant.address.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
        if let url = URL(string: "maps://?q=\(encoded)") {
            UIApplication.shared.open(url)
        }
    }

    private func priceLabel(_ price: PriceRange) -> String {
        switch price {
        case .budget:   "Budget"
        case .moderate: "Moderate"
        case .upscale:  "Upscale"
        case .fine:     "Fine Dining"
        }
    }
}

// MARK: - Info / hours / dishes sections

private extension RestaurantDetailView {
    var infoCard: some View {
        VStack(spacing: 0) {
            infoRow(icon: "mappin.and.ellipse", color: .red) {
                Button(restaurant.address) { openInMaps() }
                    .foregroundStyle(.primary)
                    .multilineTextAlignment(.leading)
                    .font(.subheadline)
            }

            // A permanently-closed place must not read "Open now" from its last schedule.
            if restaurant.isOpenForBusiness, let hours = restaurant.hours {
                Divider().padding(.leading, 44)
                hoursRow(hours)
            }

            if let phone = restaurant.phone {
                Divider().padding(.leading, 44)
                infoRow(icon: "phone.fill", color: .hfHalal) {
                    Button(phone) {
                        if let url = URL(string: "tel:\(phone.filter { $0.isNumber })") {
                            UIApplication.shared.open(url)
                        }
                    }
                    .foregroundStyle(.hfHalal)
                    .font(.subheadline)
                }
            }

            if let url = websiteURL {
                Divider().padding(.leading, 44)
                infoRow(icon: "globe", color: .blue) {
                    Link(url.absoluteString, destination: url)
                        .foregroundStyle(.blue)
                        .font(.subheadline)
                        .lineLimit(1)
                }
            }

            if let price = restaurant.priceRange {
                Divider().padding(.leading, 44)
                infoRow(icon: "dollarsign.circle.fill", color: .purple) {
                    Text(price.rawValue + " · " + priceLabel(price))
                        .font(.subheadline)
                        .foregroundStyle(.primary)
                }
            }
            // Verification date now lives in ProvenanceCard ("How we verified this").
        }
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 16))
    }

    /// "Open now · until 10 PM"-style line; expands to the full week.
    func hoursRow(_ hours: OpeningHours) -> some View {
        let open = hours.isOpen()
        return DisclosureGroup {
            VStack(alignment: .leading, spacing: 6) {
                ForEach(hours.weekdayDescriptions, id: \.self) { line in
                    Text(line)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.leading, 32)
            .padding(.bottom, 10)
        } label: {
            HStack(spacing: 12) {
                Image(systemName: "clock.fill")
                    .foregroundStyle(open ? .hfHalal : .secondary)
                    .frame(width: 20)
                Text(open ? "Open now" : "Closed")
                    .font(.subheadline)
                    .fontWeight(.semibold)
                    .foregroundStyle(open ? .hfHalal : .secondary)
                if let today = hours.todayDescription() {
                    // Strip the "Monday: " prefix — the row already says today.
                    let times = today.replacingOccurrences(
                        of: #"^[A-Za-z]+: "#, with: "", options: .regularExpression)
                    Text("· \(times)")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .tint(.secondary)
    }

    func infoRow<C: View>(
        icon: String, color: Color, @ViewBuilder content: () -> C
    ) -> some View {
        HStack(alignment: .center, spacing: 12) {
            Image(systemName: icon)
                .foregroundStyle(color)
                .frame(width: 20)
                .padding(.leading, 16)
            content()
            Spacer()
        }
        .padding(.vertical, 14)
        .padding(.trailing, 16)
    }

    var halalDishesCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Halal Dishes", systemImage: "fork.knife")
                .font(.headline)
                .padding(.horizontal, 16)
                .padding(.top, 14)

            VStack(spacing: 0) {
                ForEach(Array(restaurant.halalDishes.enumerated()), id: \.offset) { index, dish in
                    if index > 0 { Divider().padding(.leading, 16) }
                    HStack(spacing: 10) {
                        Circle()
                            .fill(.hfHalal)
                            .frame(width: 7, height: 7)
                        Text(dish)
                            .font(.subheadline)
                        Spacer()
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
                }
            }
            .padding(.bottom, 2)
        }
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 16))
    }
}

// MARK: - Quick action button

struct QuickActionButton: View {
    let icon: String
    let label: String
    let color: Color
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(spacing: 6) {
                ZStack {
                    RoundedRectangle(cornerRadius: 12)
                        .fill(color.opacity(0.12))
                        .frame(width: 52, height: 52)
                    Image(systemName: icon)
                        .font(.system(size: 20))
                        .foregroundStyle(color)
                }
                Text(label)
                    .font(.caption2)
                    .fontWeight(.medium)
                    .foregroundStyle(.secondary)
            }
            .frame(maxWidth: .infinity)
        }
        .buttonStyle(.plain)
    }
}

// MARK: - Shared components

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
        var currentY = bounds.minY
        for row in rows {
            var currentX = bounds.minX
            let rowHeight = row.map { $0.size.height }.max() ?? 0
            for item in row {
                item.view.place(at: CGPoint(x: currentX, y: currentY), proposal: ProposedViewSize(item.size))
                currentX += item.size.width + spacing
            }
            currentY += rowHeight + spacing
        }
    }

    private typealias Row = [(view: LayoutSubview, size: CGSize)]

    private func computeRows(proposal: ProposedViewSize, subviews: Subviews) -> [Row] {
        let maxWidth = proposal.width ?? 0
        var rows: [Row] = [[]]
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
