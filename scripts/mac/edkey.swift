// Checks an EdDSA update signature against a public key, without touching any private key.
// Usage: swift scripts/mac/edkey.swift <public-key-base64> <signature-base64> <file>
import CryptoKit
import Foundation

let arguments = CommandLine.arguments
guard arguments.count == 4,
      let publicKey = Data(base64Encoded: arguments[1]),
      let signature = Data(base64Encoded: arguments[2]),
      let file = FileManager.default.contents(atPath: arguments[3]),
      let key = try? Curve25519.Signing.PublicKey(rawRepresentation: publicKey),
      key.isValidSignature(signature, for: file) else {
    FileHandle.standardError.write(Data("The signature does not match the public key.\n".utf8))
    exit(1)
}
