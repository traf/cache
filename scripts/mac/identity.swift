// Exports exactly one signing identity, chosen by SHA-1 fingerprint, as PKCS#12 for the Release workflow.
// The passphrase comes from CACHE_P12_PASSWORD so it never appears in the process list.
// Usage: swift scripts/mac/identity.swift <fingerprint> <output.p12>
import CryptoKit
import Foundation
import Security

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

let arguments = CommandLine.arguments
guard arguments.count == 3, let password = ProcessInfo.processInfo.environment["CACHE_P12_PASSWORD"], !password.isEmpty
else { fail("Usage: CACHE_P12_PASSWORD=… swift identity.swift <fingerprint> <output.p12>") }
let fingerprint = arguments[1].uppercased()
let query: [String: Any] = [kSecClass as String: kSecClassIdentity, kSecReturnRef as String: true,
                            kSecMatchLimit as String: kSecMatchLimitAll]
var found: CFTypeRef?
guard SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess, let identities = found as? [SecIdentity]
else { fail("No signing identities found in the Keychain.") }
let identity = identities.first { identity in
    var certificate: SecCertificate?
    guard SecIdentityCopyCertificate(identity, &certificate) == errSecSuccess, let certificate else { return false }
    let hash = Insecure.SHA1.hash(data: SecCertificateCopyData(certificate) as Data)
    return hash.map { String(format: "%02X", $0) }.joined() == fingerprint
}
guard let identity else { fail("No identity matches \(fingerprint).") }
var parameters = SecItemImportExportKeyParameters()
parameters.version = UInt32(SEC_KEY_IMPORT_EXPORT_PARAMS_VERSION)
parameters.passphrase = Unmanaged.passUnretained(password as CFString)
var exported: CFData?
guard SecItemExport(identity, .formatPKCS12, [], &parameters, &exported) == errSecSuccess, let exported
else { fail("macOS did not allow exporting the signing identity.") }
let output = URL(fileURLWithPath: arguments[2])
guard FileManager.default.createFile(atPath: output.path, contents: exported as Data, attributes: [.posixPermissions: 0o600])
else { fail("Could not write \(output.path).") }
