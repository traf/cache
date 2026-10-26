// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Cache",
    platforms: [.macOS(.v14)],
    products: [.library(name: "CacheCore", targets: ["CacheCore"]), .executable(name: "Cache", targets: ["CacheApp"])],
    targets: [
        .target(name: "CacheCore", path: "src/sync", exclude: ["engine/release.json", "engine/NOTICE.md"]),
        .executableTarget(name: "CacheApp", dependencies: ["CacheCore"], path: "src/mac", exclude: ["Info.plist"], resources: [.process("Resources")]),
        .testTarget(name: "CacheCoreTests", dependencies: ["CacheCore"], path: "tests/sync")
    ]
)
