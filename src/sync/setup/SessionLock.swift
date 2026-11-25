import Darwin
import Foundation

/// An OS-held lock, never a PID file to delete or a stale-lock timeout to guess.
public final class SessionLock {
    public enum Failure: LocalizedError {
        case inUse, unsafe
        public var errorDescription: String? {
            switch self {
            case .inUse: "Another copy of Cache is using this connection. Quit it, then reopen Cache."
            case .unsafe: "Cache could not verify exclusive access to its private state. Keep it in place for recovery."
            }
        }
    }

    private let descriptor: Int32

    public init(directory: URL) throws {
        guard directory.isFileURL, !directory.pathComponents.contains("..") else { throw Failure.unsafe }
        var parent = open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC)
        guard parent >= 0 else { throw Failure.unsafe }
        defer { close(parent) }
        // Resolve through held descriptors so a changed parent cannot redirect the lock.
        for component in directory.pathComponents.dropFirst() {
            let next = openat(parent, component, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
            guard next >= 0 else { throw Failure.unsafe }
            close(parent)
            parent = next
        }
        var parentInfo = stat()
        guard fstat(parent, &parentInfo) == 0, parentInfo.st_uid == geteuid(), parentInfo.st_mode & 0o077 == 0 else {
            throw Failure.unsafe
        }
        let file = openat(parent, "session.lock", O_RDWR | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard file >= 0 else { throw Failure.unsafe }
        var info = stat()
        guard fstat(file, &info) == 0, info.st_mode & S_IFMT == S_IFREG,
              info.st_uid == geteuid(), info.st_nlink == 1, info.st_mode & 0o777 == 0o600 else {
            close(file)
            throw Failure.unsafe
        }
        guard flock(file, LOCK_EX | LOCK_NB) == 0 else {
            let occupied = errno == EWOULDBLOCK
            close(file)
            throw occupied ? Failure.inUse : Failure.unsafe
        }
        descriptor = file
    }

    deinit { close(descriptor) }
}
