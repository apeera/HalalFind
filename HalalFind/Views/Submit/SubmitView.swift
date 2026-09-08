import SwiftUI
import PhotosUI

struct SubmitView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(AuthService.self) private var auth
    @Environment(\.dismiss) private var dismiss

    @State private var submission = Submission()
    @State private var isSubmitting = false
    @State private var didSubmit = false
    @State private var errorMessage: String?
    @State private var pickedItem: PhotosPickerItem?
    @State private var screenshotData: Data?

    var body: some View {
        NavigationStack {
            if didSubmit {
                successView
            } else {
                formView
            }
        }
    }

    /// Cuisines a submitter can pick: the live ones from the loaded listings
    /// PLUS the static list, because a tip may describe a cuisine the DB
    /// doesn't carry yet. Trimmed, de-duplicated (duplicates would break
    /// `ForEach(id: \.self)`) and sorted case-insensitively.
    private var cuisineOptions: [String] {
        var seen = Set<String>()
        var unique: [String] = []
        for cuisine in store.availableCuisines + MockData.cuisineTypes {
            let trimmed = cuisine.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty, seen.insert(trimmed).inserted else { continue }
            unique.append(trimmed)
        }
        return unique.sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending }
    }

    private var formView: some View {
        Form {
            Section {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Know a hidden halal spot?")
                        .font(.headline)
                    Text("Tell us about a restaurant that has halal items but isn't widely known as a halal restaurant.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                .padding(.vertical, 4)
            }

            Section("Restaurant Info") {
                TextField("Restaurant Name *", text: $submission.restaurantName)
                TextField("Address", text: $submission.restaurantAddress)
                TextField("Phone Number", text: $submission.restaurantPhone)
                    .keyboardType(.phonePad)
                Picker("Cuisine", selection: $submission.cuisineType) {
                    Text("Unknown").tag(Optional<String>.none)
                    ForEach(cuisineOptions, id: \.self) { cuisine in
                        Text(cuisine).tag(Optional(cuisine))
                    }
                }
            }

            Section("Halal Details") {
                Picker("Type", selection: $submission.halalStatus) {
                    Text("Fully Halal").tag(HalalStatus.fullyHalal)
                    Text("Partial / Hidden Halal").tag(HalalStatus.partialHalal)
                }
                .pickerStyle(.segmented)

                if submission.halalStatus == .partialHalal {
                    TextField("Which dishes are halal? (e.g. Grilled Chicken, Lamb Chops)",
                              text: $submission.halalDishes,
                              axis: .vertical)
                        .lineLimit(3...5)
                }
            }

            Section("Additional Notes") {
                TextField("How did you find out? Any other details...", text: $submission.notes, axis: .vertical)
                    .lineLimit(3...6)
            }

            evidenceSection

            if let error = errorMessage {
                Section {
                    Text(error)
                        .foregroundStyle(.red)
                        .font(.caption)
                }
            }

            Section {
                Button {
                    Task { await submit() }
                } label: {
                    if isSubmitting {
                        ProgressView()
                            .frame(maxWidth: .infinity)
                    } else {
                        Text("Submit")
                            .frame(maxWidth: .infinity, alignment: .center)
                            .fontWeight(.semibold)
                    }
                }
                .disabled(submission.restaurantName.isEmpty || isSubmitting)
                .tint(.hfHalal)
            }
        }
        .navigationTitle("Add a Restaurant")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) {
                Button("Cancel") { dismiss() }
            }
        }
    }

    private var successView: some View {
        VStack(spacing: 24) {
            Spacer()
            Image(systemName: "checkmark.circle.fill")
                .font(.system(size: 72))
                .foregroundStyle(.hfHalal)
            Text("Thank you!")
                .font(.title)
                .fontWeight(.bold)
            Text("Your submission has been received and will be reviewed before being added to the app.")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 32)
            Spacer()
            Button("Done") { dismiss() }
                .buttonStyle(.borderedProminent)
                .tint(.hfHalal)
                .padding(.bottom, 32)
        }
    }

    // MARK: - Evidence (link + screenshot — leads for the review queue)

    private var evidenceSection: some View {
        Section {
            TextField("Link to a video, website, or Google Maps", text: $submission.evidenceURL)
                .keyboardType(.URL)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()

            if auth.currentUserID != nil {
                PhotosPicker(selection: $pickedItem, matching: .images) {
                    Label(screenshotData == nil ? "Attach a screenshot" : "Screenshot attached ✓",
                          systemImage: screenshotData == nil ? "photo.badge.plus" : "photo.badge.checkmark")
                        .foregroundStyle(.hfHalal)
                }
                if screenshotData != nil {
                    Button("Remove screenshot", role: .destructive) {
                        screenshotData = nil
                        pickedItem = nil
                    }
                    .font(.caption)
                }
            } else {
                Label("Sign in to attach a screenshot", systemImage: "photo.badge.plus")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        } header: {
            Text("Evidence (optional)")
        } footer: {
            Text("Seen it on TikTok or their menu? A link or screenshot helps us verify faster. We confirm every tip before it's published.")
        }
        .onChange(of: pickedItem) { _, item in
            guard let item else { return }
            Task { await loadScreenshot(item) }
        }
    }

    /// Re-encode the picked image to JPEG (strips EXIF/location metadata) and
    /// downscale — the private bucket caps files at 2 MB.
    private func loadScreenshot(_ item: PhotosPickerItem) async {
        guard let raw = try? await item.loadTransferable(type: Data.self),
              let image = UIImage(data: raw) else { return }
        let maxSide: CGFloat = 1280
        let scale = min(1, maxSide / max(image.size.width, image.size.height))
        let target = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        let renderer = UIGraphicsImageRenderer(size: target)
        let resized = renderer.image { _ in image.draw(in: CGRect(origin: .zero, size: target)) }
        screenshotData = resized.jpegData(compressionQuality: 0.7)
    }

    /// Non-empty evidence links must be plain http(s) — mirrors the DB CHECK.
    private var evidenceURLIsValid: Bool {
        let trimmed = submission.evidenceURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return true }
        guard trimmed.count <= 500, let url = URL(string: trimmed),
              let scheme = url.scheme?.lowercased() else { return false }
        return scheme == "http" || scheme == "https"
    }

    private func submit() async {
        guard evidenceURLIsValid else {
            errorMessage = "The evidence link must be a regular web address (https://…)."
            return
        }
        isSubmitting = true
        errorMessage = nil
        do {
            if let data = screenshotData, auth.currentUserID != nil {
                submission.screenshotPath = try await store.uploadEvidence(data)
            }
            try await store.submit(submission)
            didSubmit = true
        } catch {
            // Keep the form (their typed content is still in @State) and tell
            // the truth: nothing was saved. Never show the success screen on
            // failure — community tips are the data moat; don't vaporize them
            // behind a fake "received."
            errorMessage = "Couldn't send your submission — check your connection and tap Submit again."
        }
        isSubmitting = false
    }
}
