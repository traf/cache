import Foundation

/// Connect one editable file to Syncthing's native per-folder ignore files.
/// Call before starting the engine or adding a folder to its configuration.
public enum IgnoreRules {
    public static let filename = ".cacheignore"
    private static let include = "#include ../.cacheignore"

    public enum Failure: Error, LocalizedError {
        case unsafePath, invalidFile(String), changedFile

        public var errorDescription: String? {
            switch self {
            case .unsafePath: "Cache could not safely set up ignored files. Keep your Cache folders in their original locations."
            case .invalidFile(let name): "\(name) must be an ordinary UTF-8 text file. Fix it and reopen Cache."
            case .changedFile: "Ignore rules changed during setup. Reopen Cache to try again."
            }
        }
    }

    public static func install(defaults: String, root: URL, folders: [URL]) throws {
        guard !folders.isEmpty else { return }
        let root = root.standardizedFileURL
        guard root.isFileURL, FolderSafety.hasNoSymlinkComponents(root),
              try root.resourceValues(forKeys: [.isDirectoryKey]).isDirectory == true,
              folders.allSatisfy({ $0.standardizedFileURL.deletingLastPathComponent().path == root.path
                  && FolderSafety.hasNoSymlinkComponents($0) }) else { throw Failure.unsafePath }
        // Validate every destination before making any configuration changes.
        for folder in folders {
            guard try folder.resourceValues(forKeys: [.isDirectoryKey]).isDirectory == true else { throw Failure.unsafePath }
            _ = try contents(at: folder.appendingPathComponent(".stignore"))
        }
        let shared = root.appendingPathComponent(filename)
        if try contents(at: shared) == nil {
            try Data(defaults.utf8).write(to: shared, options: .withoutOverwriting)
        }
        for folder in folders {
            let file = folder.appendingPathComponent(".stignore")
            let original = try contents(at: file)
            let text = original ?? ""
            if text.components(separatedBy: .newlines).contains(where: {
                let line = $0.trimmingCharacters(in: .whitespaces)
                guard line.hasPrefix("#include ") else { return false }
                let path = String(line.dropFirst("#include ".count)).trimmingCharacters(in: .whitespaces)
                let target = path.hasPrefix("/") ? URL(fileURLWithPath: path) : folder.appendingPathComponent(path)
                return target.standardizedFileURL.path == shared.path
            }) { continue }
            let separator = text.isEmpty || text.hasSuffix("\n") ? "" : "\n"
            let next = text + separator + "\n// Shared Cache ignore rules\n" + include + "\n"
            guard try contents(at: file) == original else { throw Failure.changedFile }
            let permissions = original == nil ? nil : try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions]
            try Data(next.utf8).write(to: file, options: original == nil ? .withoutOverwriting : .atomic)
            if let permissions { try FileManager.default.setAttributes([.posixPermissions: permissions], ofItemAtPath: file.path) }
        }
    }

    private static func contents(at file: URL) throws -> String? {
        guard FolderSafety.hasNoSymlinkComponents(file) else { throw Failure.invalidFile(file.lastPathComponent) }
        guard FileManager.default.fileExists(atPath: file.path) else { return nil }
        let attributes = try FileManager.default.attributesOfItem(atPath: file.path)
        guard attributes[.type] as? FileAttributeType == .typeRegular,
              let value = String(data: try Data(contentsOf: file), encoding: .utf8) else {
            throw Failure.invalidFile(file.lastPathComponent)
        }
        return value
    }
}
