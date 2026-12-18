# Decryption trace: from ciphertext handle to accepted plaintext

**Direct answer.** In this commit a dApp requests decryption with `FHE.requestDecryption(handles, callbackSelector)`. The FHE library (1) asks the ACL to mark every handle publicly decryptable, (2) calls the `DecryptionOracle` with a per-contract `requestID` and the callback selector, and (3) stores the handles under that `requestID`. The oracle's request event is picked up off-chain by a relayer/gateway, the KMS threshold-decrypts and signs an EIP-712 payload binding the handles to the plaintext, and the relayer calls the dApp callback with `(requestID, plaintext..., signatures)`. The callback must call `FHE.checkSignatures`, which reconstructs the signed payload from calldata and asks the KMS verifier to validate it, otherwise the plaintext is accepted with no proof check. Once fulfilled, the plaintext is public forever.

Line numbers refer to the files exactly as supplied in the working set.

## Scope: what is and is not in the working set

The FHE Solidity library itself is present only as its generator template plus the generated `Impl.sol`; the ACL, DecryptionOracle and KMSVerifier implementations are external core-contracts.

`hardhat.config.ts:54-62` - `fs.copySync(sourceDir, destinationDir, { dereference: true });`

`fhevmTemp/addresses/DecryptionOracleAddress.sol:5` - `address constant DECRYPTION_ORACLE_ADDRESS = address(0);`

The actual `DecryptionOracle`, `ACL` and `KMSVerifier` sources are not in the working set (they are copied from `node_modules` into `fhevmTemp/` at test time, as above), so the on-chain oracle/KMS internals are marked **not found** below.

## 1. Lifecycle, hop by hop

### Hop 0 - the handle exists and the contract is allowed on it

A handle is a `bytes32` wrapper around a ciphertext identifier. Operations and input verification return handles, and the contract must hold an ACL allowance to use them.

`codegen/templates.ts:1028-1035` - `return e${fheType.type.toLowerCase()}.wrap(Impl.verify(externalE${fheType.type.toLowerCase()}.unwrap(inputHandle), inputProof, FheType.${fheType.isAlias ? fheType.aliasType : fheType.type}));`

`codegen/templates.ts:1354-1362` - `IACL($.ACLAddress).allowTransient(result, msg.sender);`

`codegen/templates.ts:1143-1146` - `Impl.allow(e${fheType.type.toLowerCase()}.unwrap(value), address(this));`

`examples/TestAsyncDecrypt.sol:50-51` - `FHE.allowThis(xBool);`

### Hop 1 - configure the decryption oracle

`examples/TestAsyncDecrypt.sol:47` - `FHE.setDecryptionOracle(DECRYPTION_ORACLE_ADDRESS);`

`codegen/templates.ts:556-558` - `function setDecryptionOracle(address decryptionOracle) internal {`

`codegen/templates.ts:222-225` - `$.DecryptionOracleAddress = decryptionOracle;`

`codegen/templates.ts:200-204` - `function getDecryptionRequests() internal pure returns (DecryptionRequestsStruct storage $) {`

`lib/Impl.sol:23-27` - `mapping(uint256 => bytes32[]) requestedHandles;`

### Hop 2 - the dApp requests decryption

`examples/TestAsyncDecrypt.sol:101` - `FHE.requestDecryption(cts, this.callbackBool.selector);`

`codegen/templates.ts:1202-1213` - `) internal returns (uint256 requestID) {`

`codegen/templates.ts:1206-1207` - `requestID = $.counterRequest;`

### Hop 3 - the ACL is told the handles may be decrypted publicly

`codegen/templates.ts:1209` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`

`codegen/templates.ts:437-441` - `function allowForDecryption(bytes32[] memory handlesList) external;`

This is the declassification step: it happens before any oracle call, and it is permanent ACL state.

### Hop 4 - the oracle is called, then the handles are stored

`codegen/templates.ts:1210` - `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`

`codegen/templates.ts:486-496` - `function requestDecryption(uint256 requestID, bytes32[] calldata ctsHandles, bytes4 callbackSelector) external;`

`codegen/templates.ts:1211-1212` - `saveRequestedHandles(requestID, ctsHandles);`

`codegen/templates.ts:1232-1238` - `if ($.requestedHandles[requestID].length != 0) {`

`codegen/templates.ts:1237` - `$.requestedHandles[requestID] = handlesList;`

### Hop 5 - the oracle emits the request event

The event shape consumed by the harness is:

`test/asyncDecrypt.ts:59-61` - `(uint256 indexed counter, uint256 requestID, bytes32[] cts, address contractCaller, bytes4 callbackSelector)`

`test/asyncDecrypt.ts:78-80` - `'DecryptionRequest',`

The oracle implementation that emits it is not in the working set.

### Hop 6 - off-chain: gateway/relayer forwards to the KMS

`docs/smart_contracts/d_re_ecrypt_compute.md:60-64` - `The Gateway acts as an oracle service, listening for decryption request events emitted by the blockchain.`

`docs/smart_contracts/d_re_ecrypt_compute.md:12-14` - `Stored securely in the Key Management System (KMS).`

`docs/smart_contracts/decryption/decrypt_details.md:7-9` - `Relayers are the only accounts authorized to fulfill decryption requests.`

### Hop 7 - KMS produces plaintext plus EIP-712 signatures

`test/asyncDecrypt.ts:216-238` - `PublicDecryptVerification: [`

`test/asyncDecrypt.ts:199-210` - `const signature = await kmsSign(handlesList, decryptedResult, kmsSigner);`

`test/asyncDecrypt.ts:240` - `const signature = await kmsSigner.signTypedData(domain, types, message);`

The signed message is `{ ctHandles, decryptedResult }` only; the requestID is not part of it.

### Hop 8 - the relayer delivers the callback transaction

`test/asyncDecrypt.ts:167-169` - `decryptedResult = '0x' + encodedData.slice(66).slice(0, -64);`

`test/asyncDecrypt.ts:173-185` - `const tx = await relayer.sendTransaction(txData);`

The calldata is `callbackSelector + abi.encode(requestID, plaintext..., signatures)`.

### Hop 9 - the callback receives the decoded plaintext

`examples/TestAsyncDecrypt.sol:113` - `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`

`docs/smart_contracts/decryption/decrypt_details.md:58-60` - `Notice that the callback should be protected by the`

Note that in this contract the callback is simply `public`; there is no `onlyGateway` modifier.

### Hop 10 - the callback verifies the KMS proof

`examples/TestAsyncDecrypt.sol:114` - `FHE.checkSignatures(requestID, signatures);`

`codegen/templates.ts:1220-1227` - `revert InvalidKMSSignatures();`

Inside `checkSignatures`:

`codegen/templates.ts:1190-1196` - `revert NoHandleFoundForRequestID();`

`codegen/templates.ts:1244-1258` - `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`

`codegen/templates.ts:470-484` - `function verifyDecryptionEIP712KMSSignatures(`

`codegen/templates.ts:1263-1285` - `revert UnsupportedHandleType();`

`codegen/templates.ts:1226` - `emit DecryptionFulfilled(requestID);`

### Hop 11 - the application consumes the plaintext

`examples/TestAsyncDecrypt.sol:115` - `yBool = decryptedInput;`

`docs/smart_contracts/d_re_ecrypt_compute.md:55` - `After the decryption is performed on the blockchain, the decrypted result is exposed to everyone who has access to the blockchain.`

## 2. Every function that can request decryption

### Library-level requesters (the complete set in the working set)

| Function | Citation | Caller | Access granted |
| --- | --- | --- | --- |
| `FHE.requestDecryption(bytes32[],bytes4)` | `codegen/templates.ts:1202-1213` | `internal`; any contract code. External callers are whoever the contract exposes. | Permanent public decryptability of every handle, registration under `requestID`, KMS decryption, callback delivery of plaintext. |
| `FHE.makePubliclyDecryptable(eXXX)` | `codegen/templates.ts:1159-1162` | `internal`; any contract code. | Permanent public decryptability, no oracle request and no callback. |
| `FHE.setDecryptionOracle(address)` | `codegen/templates.ts:556-558` | `internal`; any contract code. | No access to handles; redirects future requests to a chosen oracle. |
| `FHE.toBytes32(eXXX)` | `codegen/templates.ts:1294-1296` | `internal`; any contract code. | None; pure unwrap. |
| `FHE.loadRequestedHandles(uint256)` | `codegen/templates.ts:1190-1196` | `internal view`; any contract code. | Read-only view of handles already stored. |

`FHE.requestDecryption` is the only function in the generated library that invokes the `DecryptionOracle`; `FHE.makePubliclyDecryptable` bypasses the oracle and writes the ACL directly.

`codegen/templates.ts:1209` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`

`codegen/templates.ts:1160` - `Impl.makePubliclyDecryptable(e${fheType.type.toLowerCase()}.unwrap(value));`

### dApp-level request wrappers

Every `request*` function in the example contract is `public` with no access modifier, so anyone can trigger the decryption of the contract-owned handles (`xBool`, `xUint64`, ...).

`examples/TestAsyncDecrypt.sol:76-80` - `function requestBoolInfinite() public {`

`examples/TestAsyncDecrypt.sol:98-102` - `function requestBool() public {`

`examples/TestAsyncDecrypt.sol:105-110` - `function requestFakeBool() public {`

`examples/TestAsyncDecrypt.sol:128-133` - `function requestUint8() public {`

`examples/TestAsyncDecrypt.sol:183-189` - `function requestUint32(uint32 input1, uint32 input2) public {`

`examples/TestAsyncDecrypt.sol:217-222` - `function requestUint64() public {`

`examples/TestAsyncDecrypt.sol:255-259` - `function requestUint128() public {`

`examples/TestAsyncDecrypt.sol:278-282` - `function requestUint256() public {`

`examples/TestAsyncDecrypt.sol:301-374` - `function requestEbytes64NonTrivial(externalEbytes64 inputHandle, bytes calldata inputProof) public {`

`examples/TestAsyncDecrypt.sol:377-381` - `function requestAddress() public {`

`examples/TestAsyncDecrypt.sol:384-389` - `function requestSeveralAddresses() public {`

`examples/TestAsyncDecrypt.sol:432-441` - `function requestMixedBytes256(externalEbytes256 inputHandle, bytes calldata inputProof) public {`

The same pattern covers the remaining `request*NonTrivial`, `requestEbytes*Trivial`, and `requestFake*` functions in the file.

### Off-chain requesters and helpers

`test/fhevmjsMocked.ts:138-157` - `export const userDecryptRequestMocked =`

This requests *user re-encryption* rather than on-chain public decryption. It is gated by the user's EIP-712 signature and by ACL permission for both user and contract.

`test/asyncDecrypt.ts:89-108` - `export const awaitAllDecryptionResults = async (): Promise<void> => {`

`test/asyncDecrypt.ts:112-197` - `const fulfillAllPastRequestsIds = async (mocked: boolean) => {`

The last one is the mocked relayer that fulfils requests; it is not a requester.

### Who is actually allowed to request

The library imposes no caller check; the ACL does. The evidence in this working set:

`codegen/templates.ts:1156-1158` - `The caller must be allowed to use handle for makePubliclyDecryptable() to succeed.`

`examples/TestAsyncDecrypt.sol:108` - `This should revert because the previous ebool is not honestly obtained`

Whether `allowForDecryption` itself enforces per-handle caller allowance is an **inference**: the ACL implementation is not in the working set, but the sibling comment above and the fake-handle tests both point to ACL-side authorization.

## 3. Checks on the returned plaintext or proof

### Checks that are performed, in order

1. Request must be known: `codegen/templates.ts:1190-1196` - `if ($.requestedHandles[requestID].length == 0) {`
2. Handle type must be supported and determines the signed length: `codegen/templates.ts:1263-1285` - `FheType typeCt = FheType(uint8(handlesList[i][30]));`
3. The signed payload is rebuilt from calldata, not from decoded arguments: `codegen/templates.ts:1245-1250` - `calldatacopy(add(decryptedResult, 0x20), start, length)`
4. KMS signatures must verify over `(handlesList, decryptedResult)`: `codegen/templates.ts:1252-1257` - `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`
5. Boolean result must be true: `codegen/templates.ts:1223-1225` - `revert InvalidKMSSignatures();`
6. Duplicate request ID is rejected: `codegen/templates.ts:1234-1236` - `revert HandlesAlreadySavedForRequestID();`
7. In the mocked relayer, every handle must be ACL-allowed for decryption: `test/asyncDecrypt.ts:137-145` - `throw new Error('Some handle is not authorized for decryption');`
8. In the user re-encryption path, the EIP-712 signature must recover the user: `test/fhevmjsMocked.ts:192-194` - `throw new Error('Invalid EIP-712 signature!');`
9. In the user re-encryption path, user and contract must both be ACL-allowed and must differ: `test/fhevmjsMocked.ts:196-211` - `const userAllowed = await acl.persistAllowed(ctHandle, userAddress);`

### Places where a result is accepted without a check

- A callback that does not call `checkSignatures` accepts whatever plaintext arguments it is given. The documented example does exactly that, relying on `onlyGateway`: `docs/smart_contracts/decryption/decrypt.md:47-50` - `function myCustomCallback(uint256 /*requestID*/, bool decryptedInput) public onlyGateway returns (bool) {`
- In this commit's example contract, callbacks are public and have no `onlyGateway`; `checkSignatures` is the only gate. `examples/TestAsyncDecrypt.sol:113` - `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`
- The infinite-loop callback verifies the proof and then never returns, so the plaintext is never accepted but the fulfillment permanently fails: `examples/TestAsyncDecrypt.sol:83-95` - `while (true) {`
- The mocked relayer reads plaintext from a local database that explicitly bypasses the ACL: `test/asyncDecrypt.ts:147` - `const values = await Promise.all(handles.map(async (handle: string) => await getClearText(handle)));`
- `test/coprocessorUtils.ts:32-34` - `// Decrypt any handle, bypassing ACL`
- `test/coprocessorUtils.ts:40` - `db.get('SELECT clearText FROM ciphertexts WHERE handle = ?', [handle], (err, row) => {`
- The documented debug decryptor bypasses the ACL in mocked mode only: `docs/smart_contracts/debug_decrypt.md:15-18` - `functions allow decryption without ACL authorization`
- After its ACL check, the mocked user-decryption path also calls `getClearText`: `test/fhevmjsMocked.ts:219-220` - `handles.map(async (handleContractPair) => await BigInt(await getClearText(handleContractPair.ctHandle))),`
- `requestDecryption` does not check that `callbackSelector` exists, nor the handle types; type validation is deferred until the callback calls `checkSignatures`: `codegen/templates.ts:1202-1213` - `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`

### Observations on the verification design (inference)

- The signed EIP-712 message contains only handles and plaintext, not `requestID` or the dApp address: `test/asyncDecrypt.ts:223-234` - `ctHandles: handlesList,`. A valid signature can therefore be replayed for another request ID, or another contract, that stored the same handles. Impact is low because the plaintext is identical, but `DecryptionFulfilled` can be re-emitted.
- `checkSignatures` has no "already fulfilled" flag, so it can be called repeatedly with the same signatures: `codegen/templates.ts:1220-1227` - `emit DecryptionFulfilled(requestID);`.
- Because `verifySignatures` copies calldata at a fixed offset, the callback's ABI layout is part of the security contract; the `128/192/320` byte entries for bytes types are ABI offsets plus lengths plus data: `codegen/templates.ts:1283` - `signedDataLength += 32; // add offset of signatures`.

## 4. What an attacker who can request decryptions can learn

### Can

- Learn the plaintext of any handle that the attacker (or a contract they drive) is ACL-allowed to use, because requesting decryption makes it publicly decryptable: `codegen/templates.ts:1209` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`
- Keep it: the ACL entry is permanent, and the plaintext is then exposed on-chain: `docs/smart_contracts/d_re_ecrypt_compute.md:55` - `the decrypted result is exposed to everyone who has access to the blockchain.`
- Learn handle metadata without decrypting: handles are deterministic and encode index, chain ID, type and version. `test/encryptedERC20/EncryptedERC20.ts:29-39` - `expect(balanceHandleAlice.slice(62, 64)).to.eq('05');`
- Learn one bit or more by inference if a contract lets them compute on a victim's handle and then decrypt the *result*: `docs/smart_contracts/acl/acl_examples.md:113-120` - `The target's balance is equal to or less than 100 tokens.`
- Trigger declassification of any contract-owned handle if the contract exposes a public request wrapper, as `TestAsyncDecrypt` does: `examples/TestAsyncDecrypt.sol:98-102` - `FHE.requestDecryption(cts, this.callbackBool.selector);`

### Cannot

- Decrypt a handle that is not allowed to them. The ACL is the gate, and the fake-handle tests expect a revert: `examples/TestAsyncDecrypt.sol:105-110` - `FHE.requestDecryption(cts, this.callbackBool.selector);`
- Re-encrypt another user's handle without being that user or an allowed contract: `test/fhevmjsMocked.ts:202-207` - `throw new Error('User is not authorized to reencrypt this handle!');`
- Forge a KMS proof or pass `checkSignatures` with wrong plaintext: `codegen/templates.ts:1252-1257` - `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`
- Recover plaintext from the handle itself; it is a derived identifier, not the ciphertext (inference from the handle construction asserted in the test above).
- Recover the KMS private key; it is held threshold-wise by the KMS: `docs/smart_contracts/d_re_ecrypt_compute.md:12-14` - `Stored securely in the Key Management System (KMS).`

### Where the boundary is enforced

- ACL contract (allow/allowTransient/isAllowed/allowForDecryption/isAllowedForDecryption). Interface only in this pack: `codegen/templates.ts:428-448` - `function isAllowed(bytes32 handle, address account) external view returns (bool);`
- FHEVMExecutor ACL checks on operations - not in the working set.
- KMSVerifier threshold-signature verification - interface only: `codegen/templates.ts:470-484` - `) external returns (bool);`
- KMS key custody and threshold MPC - documented: `docs/smart_contracts/d_re_ecrypt_compute.md:12-14` - `Used for decrypting ciphertexts when necessary`
- Callback-side proof check: `codegen/templates.ts:1220-1227` - `bool isVerified = verifySignatures(handlesList, signatures);`
- Contract-side `isSenderAllowed` checks are the recommended mitigation for inference attacks: `docs/smart_contracts/acl/acl_examples.md:122` - `to verify that the sender has legitimate access to the encrypted amount`
- Relayer authorization: `docs/smart_contracts/decryption/decrypt_details.md:7-9` - `The role of the `GatewayContract`, however, is to independently verify the KMS signature during execution.`

## 5. Not found / could not read

- `DecryptionOracle` implementation: not in the working set. It matters because it owns event emission, handle validation, KMS forwarding and fulfillment authorization.
- `ACL` implementation: not in the working set. It matters because it is the actual confidentiality boundary; I could only cite its interface and the tests' expected reverts.
- `KMSVerifier` implementation: not in the working set. It matters because threshold signature validation is asserted, not verified here.
- Generated `lib/FHE.sol`: not in the working set; all FHE-side line citations come from its template `codegen/templates.ts`.
- Gateway/relayer service code and the `@httpz/sdk` re-encryption client: not in the working set; the re-encryption description is from docs and the mocked test.
- `test/instance.ts`, `test/utils.ts`, `test/signers.ts`: referenced by tests but omitted from the working set, so `createInstances`/`userDecryptSingleHandle` internals are not verifiable.
- A discrepancy worth flagging: the docs describe `Gateway.requestDecryption(cts, callbackSelector, msgValue, maxTimestamp, passSignaturesToCaller)` and `onlyGateway` callbacks, while the code at this commit exposes `FHE.requestDecryption(bytes32[], bytes4)` and verifies via `FHE.checkSignatures`. The docs appear stale relative to the code (inference).

No code change is proposed; this is a read-only trace.