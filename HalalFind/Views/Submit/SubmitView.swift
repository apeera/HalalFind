import SwiftUI

struct SubmitView: View {
    @Environment(RestaurantStore.self) private var store
    @Environment(\.dismiss) private var dismiss

    @State private var submission = Submission()
    @State private var isSubmitting = false
    @State private var didSubmit = false
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            if didSubmit {
                successView
            } else {
                formView
            }
        }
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
                    ForEach(MockData.cuisineTypes, id: \.self) { cuisine in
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

    private func submit() async {
        isSubmitting = true
        errorMessage = nil
        do {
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
