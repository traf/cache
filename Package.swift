// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Cache",
    platforms: [.macOS(.v14)],
    products: [.library(name: "CacheCore", targets: ["CacheCore"]), .executable(name: "Cache", targets: ["CacheApp"])],
    targets: [
        .binaryTarget(name: "Sparkle", url: "https://github.com/sparkle-project/Sparkle/releases/download/2.10.1/Sparkle-for-Swift-Package-Manager.zip",
                      checksum: "4c2e48a3e50ebcc2c88a58a4c7264a1a99c3c31857ce754357afb9cdb323022a"),
        .target(name: "CacheCore", path: "src/sync", exclude: ["engine/release.json", "engine/NOTICE.md"]),
        .executableTarget(name: "CacheApp", dependencies: ["CacheCore", "Sparkle"], path: "src/mac", exclude: ["Info.plist", "updates/NOTICE.md", "updates/config.json"], resources: [.process("Resources")]),
        .testTarget(name: "CacheCoreTests", dependencies: ["CacheCore"], path: "tests/sync"),
        .testTarget(name: "CacheAppTests", dependencies: ["CacheApp"], path: "tests/mac")
    ]
)
