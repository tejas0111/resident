# Decryption trace

## Answer first

- The request entry point is `lib/FHE.sol:9442` - `function requestDecryption(`.
- It first asks the ACL to mark the handles decryptable: `lib/FHE.sol:9449` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`.
- It then calls the configured oracle: `lib/FHE.sol:9450` - `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`.
- It stores the requested handles under a per-contract request ID: `lib/FHE.sol:9451` - `saveRequestedHandles(requestID, ctsHandles);`.
- The callback-side verifier is `lib/FHE.sol:9460` - `function checkSignatures(uint256 requestID, bytes[] memory signatures) internal {`.
- The KMS verifier call is `lib/FHE.sol:9493` - `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`.
- Public decryption is not private: `docs/smart_contracts/d_re_ecrypt_compute.md:55` - `After the decryption is performed on the blockchain, the decrypted result is exposed to everyone who has access to the blockchain.`

---

## 1. The lifecycle, hop by hop

### Hop 0 — a handle exists

- A handle comes from input verification: `lib/FHE.sol:8496` - `return ebool.wrap(Impl.verify(externalEbool.unwrap(inputHandle), inputProof, FheType.Bool));`.
- The executor verifies the ciphertext and the proof: `lib/Impl.sol:663` - `result = IFHEVMExecutor($.FHEVMExecutorAddress).verifyCiphertext(inputHandle, msg.sender, inputProof, toType);`.
- The caller gets transient ACL access to the verified handle: `lib/Impl.sol:664` - `IACL($.ACLAddress).allowTransient(result, msg.sender);`.

### Hop 1 — the dApp grants access

- The contract allows itself: `lib/FHE.sol:8870` - `Impl.allow(ebool.unwrap(value), address(this));`.
- The ACL `allow` call is: `lib/Impl.sol:767` - `IACL($.ACLAddress).allow(handle, account);`.

### Hop 2 — the decryption oracle is configured

- The example sets it in the constructor: `examples/TestAsyncDecrypt.sol:47` - `FHE.setDecryptionOracle(DECRYPTION_ORACLE_ADDRESS);`.
- The address is stored in the decryption-requests struct: `lib/Impl.sol:422` - `$.DecryptionOracleAddress = decryptionOracle;`.
- The struct also holds the counter and the requested handles: `lib/Impl.sol:26` - `mapping(uint256 => bytes32[]) requestedHandles;`.

### Hop 3 — the typed handle is converted to `bytes32`

- Example for `ebool`: `lib/FHE.sol:9531` - `ct = ebool.unwrap(value);`.

### Hop 4 — the contract requests decryption

- The request ID is read from the contract-local counter: `lib/FHE.sol:9447` - `requestID = $.counterRequest;`.
- The ACL is asked to authorize public decryption: `lib/FHE.sol:9449` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`.
- The oracle is called: `lib/FHE.sol:9450` - `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`.
- The handles are saved for the callback: `lib/FHE.sol:9451` - `saveRequestedHandles(requestID, ctsHandles);`.
- The counter is incremented: `lib/FHE.sol:9452` - `$.counterRequest++;`.

### Hop 5 — the ACL marks the handles publicly decryptable

- The ACL interface exposes: `lib/Impl.sol:352` - `function allowForDecryption(bytes32[] memory handlesList) external;`.
- It also exposes a public status query: `lib/Impl.sol:359` - `function isAllowedForDecryption(bytes32 handle) external view returns (bool);`.
- The ACL implementation itself is not attached; only this interface and placeholder address exist at `fhevmTemp/addresses/ACLAddress.sol:5` - `address constant aclAdd = address(0);`.

### Hop 6 — the oracle records the request

- The oracle interface is: `lib/FHE.sol:47` - `function requestDecryption(uint256 requestID, bytes32[] calldata ctsHandles, bytes4 callbackSelector) external;`.
- The test harness observes this event shape: `test/asyncDecrypt.ts:60` - `'(uint256 indexed counter, uint256 requestID, bytes32[] cts, address contractCaller, bytes4 callbackSelector)'`.

### Hop 7 — off-chain relayer and KMS

- Only relayers are authorized to fulfill: `docs/smart_contracts/decryption/decrypt_details.md:9` - `Relayers are the only accounts authorized to fulfill decryption requests.`.
- The documented flow is: `docs/smart_contracts/d_re_ecrypt_compute.md:63` - `The Gateway acts as an oracle service, listening for decryption request events emitted by the blockchain. Upon receiving such a request, the Gateway interacts with the KMS to decrypt the ciphertext and sends the plaintext back to the smart contract via a callback function.`.
- In the mocked test flow, fulfillment is triggered by: `test/asyncDecrypt.ts:102` - `await fulfillAllPastRequestsIds(networkName === 'hardhat');`.
- The mocked relayer reads plaintext from its local database: `test/asyncDecrypt.ts:147` - `const values = await Promise.all(handles.map(async (handle: string) => await getClearText(handle)));`.
- It computes KMS signatures: `test/asyncDecrypt.ts:171` - `const decryptResultsEIP712signatures = await computeDecryptSignatures(handles, decryptedResult);`.
- It sends the callback transaction as the relayer: `test/asyncDecrypt.ts:184` - `const tx = await relayer.sendTransaction(txData);`.

### Hop 8 — the callback receives plaintext

- Example callback: `examples/TestAsyncDecrypt.sol:113` - `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`.
- The documented convention includes the gateway guard: `docs/smart_contracts/decryption/decrypt.md:47` - `function myCustomCallback(uint256 /*requestID*/, bool decryptedInput) public onlyGateway returns (bool) {`.

### Hop 9 — the callback verifies the KMS proof

- The callback calls: `examples/TestAsyncDecrypt.sol:114` - `FHE.checkSignatures(requestID, signatures);`.
- The stored handles are loaded: `lib/FHE.sol:9461` - `bytes32[] memory handlesList = loadRequestedHandles(requestID);`.
- The expected signed length is computed from the handle types: `lib/FHE.sol:9486` - `uint256 length = getSignedDataLength(handlesList);`.
- The signed plaintext bytes are copied from calldata: `lib/FHE.sol:9489` - `calldatacopy(add(decryptedResult, 0x20), start, length) // Copy the relevant part of calldata to decryptedResult memory`.
- The KMS verifier is called: `lib/FHE.sol:9493` - `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`.
- A failed verification reverts: `lib/FHE.sol:9464` - `revert InvalidKMSSignatures();`.
- A successful verification emits: `lib/FHE.sol:9466` - `emit DecryptionFulfilled(requestID);`.

### Hop 10 — the dApp consumes the plaintext

- Example state update: `examples/TestAsyncDecrypt.sol:115` - `yBool = decryptedInput;`.

---

## 2. Every function that can request a decryption

### A. `FHE.requestDecryption`

- It is an internal library function: `lib/FHE.sol:9442` - `function requestDecryption(`.
- Its documented purpose includes the ACL call: `lib/FHE.sol:9440` - `@notice  Also does the needed call to ACL::allowForDecryption with requested handles.`.
- It has no caller modifier; any contract using the library can call it. Examples expose it through public functions: `examples/TestAsyncDecrypt.sol:98` - `function requestBool() public {`.
- Another public entry point accepts a user-supplied encrypted input: `examples/TestAsyncDecrypt.sol:235` - `function requestUint64NonTrivial(externalEuint64 inputHandle, bytes calldata inputProof) public {`.
- The input is verified before it is requested: `examples/TestAsyncDecrypt.sol:236` - `euint64 inputNonTrivial = FHE.fromExternal(inputHandle, inputProof);`.
- The only visible on-chain gate is the ACL call: `lib/FHE.sol:9449` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`.
- Access granted: the handles become publicly decryptable, and the contract stores them for its callback. Storage: `lib/FHE.sol:9451` - `saveRequestedHandles(requestID, ctsHandles);`.
- The public consequence is documented: `docs/smart_contracts/d_re_ecrypt_compute.md:55` - `After the decryption is performed on the blockchain, the decrypted result is exposed to everyone who has access to the blockchain.`.

### B. `FHE.makePubliclyDecryptable` / `Impl.makePubliclyDecryptable`

- The typed wrapper calls the implementation: `lib/FHE.sol:8886` - `Impl.makePubliclyDecryptable(ebool.unwrap(value));`.
- The implementation calls the ACL: `lib/Impl.sol:780` - `IACL($.ACLAddress).allowForDecryption(handleArray);`.
- The caller restriction is described in comments: `lib/Impl.sol:772` - `The caller must be allowed to use handle for makePubliclyDecryptable() to succeed.`.
- It reverts otherwise: `lib/Impl.sol:773` - `If not, makePubliclyDecryptable() reverts.`.
- Example use: `examples/MakePubliclyDecryptable.sol:22` - `function makePubliclyDecryptableBool() public {`.
- The example marks the value: `examples/MakePubliclyDecryptable.sol:24` - `FHE.makePubliclyDecryptable(valueb);`.
- Access granted: public decryptability; there is no oracle request or callback in this function. Status can be read with `lib/FHE.sol:8894` - `return Impl.isPubliclyDecryptable(ebool.unwrap(value));`.

### C. Direct `IACL.allowForDecryption`

- The interface is public: `lib/Impl.sol:352` - `function allowForDecryption(bytes32[] memory handlesList) external;`.
- Who may call it and what it grants are decided by the ACL implementation, which is not attached. The interface says it allows a list of handles to be decrypted.

### D. Direct `IDecryptionOracle.requestDecryption`

- The oracle interface is external: `lib/FHE.sol:47` - `function requestDecryption(uint256 requestID, bytes32[] calldata ctsHandles, bytes4 callbackSelector) external;`.
- Any address can call the oracle contract at the ABI level; whether the oracle accepts the request, who it calls back, and how it authenticates the caller are not in the attached files. The placeholder address is `fhevmTemp/addresses/DecryptionOracleAddress.sol:5` - `address constant DECRYPTION_ORACLE_ADDRESS = address(0);`.

### E. Adjacent path: user re-encryption

- Re-encryption is the non-public alternative: `docs/smart_contracts/decryption/reencryption.md:3` - `Re-encryption is required when you want a user to access their private data without it being exposed to the blockchain.`.
- It re-encrypts under the user's key: `docs/smart_contracts/decryption/reencryption.md:19` - `This ensures that the data remains encrypted under the blockchain’s FHE key but can be securely shared with a user by re-encrypting it under the user’s NaCl public key.`.
- The mocked user-decrypt path checks the user: `test/fhevmjsMocked.ts:202` - `if (!userAllowed) {`.
- It rejects an unauthorized user: `test/fhevmjsMocked.ts:203` - `throw new Error('User is not authorized to reencrypt this handle!');`.
- It also checks the contract: `test/fhevmjsMocked.ts:206` - `throw new Error('dApp contract is not authorized to reencrypt this handle!');`.
- The ACL requirement is documented: `docs/smart_contracts/acl/acl_examples.md:143` - `If a ciphertext can be reencrypted by a user, explicit access must be granted to them.`.

### F. Test-only plaintext access (not a decryption request)

- In mocked mode, decrypt helpers read plaintext directly: `test/instance.ts:120` - `return (await getClearText(handle)) === '1';`.
- The helper explicitly bypasses the ACL: `test/coprocessorUtils.ts:32` - `// Decrypt any handle, bypassing ACL`.
- The docs scope this to mocked environments: `docs/smart_contracts/debug_decrypt.md:15` - `functions work **only in mocked environments**`.
- The docs say it bypasses ACL authorization: `docs/smart_contracts/debug_decrypt.md:18` - `functions allow decryption without ACL authorization, useful for verifying encrypted operations during development and testing.`.

### G. Not found in the attached set

- `GatewayCaller` and `Gateway.requestDecryption` are only in the docs, not in the attached source: `docs/smart_contracts/decryption/decrypt.md:44` - `Gateway.requestDecryption(cts, this.myCustomCallback.selector, 0, block.timestamp + 100, false);`.
- The docs say contracts must extend `GatewayCaller`: `docs/smart_contracts/decryption/decrypt.md:18` - `Decryption in HTTPZ is an asynchronous process that involves the Gateway and Key Management System (KMS).`.
- No `onlyGateway` modifier source is attached. It is only recommended in the docs: `docs/smart_contracts/decryption/decrypt_details.md:64` - `Notice that the callback should be protected by the`.
- No `maxTimestamp`, `msgValue` or `passSignaturesToCaller` exists in the attached request path. The docs describe them: `docs/smart_contracts/decryption/decrypt_details.md:60` - `is the maximum timestamp after which the callback will not be able to receive the results of decryption`.
- The attached request signature takes only handles and a selector: `lib/FHE.sol:9443` - `bytes32[] memory ctsHandles,`.
- The docs show a different signature: `docs/smart_contracts/decryption/decrypt_details.md:17` - `uint256[] calldata ctsHandles,`.

I searched the attached `lib/`, `examples/`, `test/`, `docs/`, `tasks/`, `codegen/` and `fhevmTemp/addresses/` files for `GatewayCaller`, `onlyGateway`, `maxTimestamp`, `msgValue` and `passSignaturesToCaller`; only the documentation references above were found.

---

## 3. Checks on the returned plaintext or proof

### Checks at request time

- ACL authorization is requested before the oracle call: `lib/FHE.sol:9449` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`.
- A request ID may not be reused: `lib/FHE.sol:9474` - `if ($.requestedHandles[requestID].length != 0) {`.
- The duplicate case reverts: `lib/FHE.sol:9475` - `revert HandlesAlreadySavedForRequestID();`.

### Checks at callback time

- The request must have stored handles: `lib/FHE.sol:9432` - `if ($.requestedHandles[requestID].length == 0) {`.
- Otherwise it reverts: `lib/FHE.sol:9433` - `revert NoHandleFoundForRequestID();`.
- The handle type is read from byte 30: `lib/FHE.sol:9507` - `FheType typeCt = FheType(uint8(handlesList[i][30]));`.
- Ordinary types get 32 bytes: `lib/FHE.sol:9508` - `if (uint8(typeCt) < 9) {`.
- Unsupported types revert: `lib/FHE.sol:9520` - `revert UnsupportedHandleType();`.
- The signatures offset is included in the signed length: `lib/FHE.sol:9523` - `signedDataLength += 32; // add offset of signatures`.
- The KMS verifier result is checked: `lib/FHE.sol:9462` - `bool isVerified = verifySignatures(handlesList, signatures);`.
- Failure reverts: `lib/FHE.sol:9464` - `revert InvalidKMSSignatures();`.
- Success emits the event: `lib/FHE.sol:9466` - `emit DecryptionFulfilled(requestID);`.

### Accepted without a check, or check missing

- The example callbacks are public and have no `onlyGateway` modifier: `examples/TestAsyncDecrypt.sol:113` - `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`.
- The docs recommend the modifier: `docs/smart_contracts/decryption/decrypt_details.md:64` - `Notice that the callback should be protected by the`.
- The KMS-signed payload does not include `requestID`: `test/asyncDecrypt.ts:226` - `name: 'ctHandles',`.
- It also does not include a nonce or callback selector; it contains only handles and result: `test/asyncDecrypt.ts:230` - `name: 'decryptedResult',`.
- Inference: a valid signature bundle can be replayed to another request ID whose handles list is identical, because `checkSignatures` loads handles by request ID but the signature covers only handles and result. There is no consumed marker: `lib/FHE.sol:9466` - `emit DecryptionFulfilled(requestID);` is the only fulfillment record.
- The callback's typed plaintext argument is used directly after `checkSignatures`: `examples/TestAsyncDecrypt.sol:115` - `yBool = decryptedInput;`. There is no independent comparison of the typed argument to the handle list in the attached code.
- `callbackBoolInfinite` can be made to loop forever after verifying: `examples/TestAsyncDecrypt.sol:90` - `while (true) {`.
- The mocked relayer checks ACL before reading plaintext: `test/asyncDecrypt.ts:141` - `handles.map(async (handle: string) => acl.isAllowedForDecryption(handle)),`.
- It rejects unauthorized handles: `test/asyncDecrypt.ts:144` - `throw new Error('Some handle is not authorized for decryption');`.
- It then reads plaintext from the local database: `test/asyncDecrypt.ts:147` - `const values = await Promise.all(handles.map(async (handle: string) => await getClearText(handle)));`.
- The test-only helper accepts plaintext without ACL: `test/instance.ts:120` - `return (await getClearText(handle)) === '1';`.
- The local plaintext store is explicitly unchecked: `test/coprocessorUtils.ts:32` - `// Decrypt any handle, bypassing ACL`.
- In the mocked user-decrypt path, plaintext is read after ACL/signature checks: `test/fhevmjsMocked.ts:219` - `handles.map(async (handleContractPair) => await BigInt(await getClearText(handleContractPair.ctHandle))),`.
- If a dApp callback omits `checkSignatures`, arbitrary plaintext can be accepted; the library warns: `lib/FHE.sol:9457` - `otherwise fake decryption results could be submitted.`.
- The library also instructs where it must be called: `lib/FHE.sol:9456` - `MUST be called inside the callback function the dApp contract to verify the signatures,`.

---

## 4. Attacker who can request decryptions

### What they can learn

- A handle exposes metadata, not plaintext. The mocked handle builder writes the index: `test/fhevmjsMocked.ts:369` - `dataInput.set([i], 21);`.
- It writes the chain ID: `test/fhevmjsMocked.ts:376` - `dataInput.set(chainIdBuffer, 22);`.
- It writes the type and version: `test/fhevmjsMocked.ts:379` - `dataInput.set([ENCRYPTION_TYPES[v], 0], 30);`.
- The test comments document the same layout: `test/encryptedERC20/EncryptedERC20.ts:36` - `// Byte30: type is euint64 (so position 5 in the FheType enum)`.
- They can query whether they have access: `lib/Impl.sol:810` - `return IACL($.ACLAddress).isAllowed(handle, account);`.
- They can query whether a handle is publicly decryptable: `lib/FHE.sol:8894` - `return Impl.isPubliclyDecryptable(ebool.unwrap(value));`.
- If allowed and they request decryption, the plaintext becomes public: `docs/smart_contracts/d_re_ecrypt_compute.md:55` - `After the decryption is performed on the blockchain, the decrypted result is exposed to everyone who has access to the blockchain.`.
- The request itself is public metadata: `test/asyncDecrypt.ts:60` - `'(uint256 indexed counter, uint256 requestID, bytes32[] cts, address contractCaller, bytes4 callbackSelector)'`.
- For re-encryption, if the user and contract are both allowed, the user can decrypt with a signed key: `docs/smart_contracts/acl/acl_examples.md:143` - `If a ciphertext can be reencrypted by a user, explicit access must be granted to them.`.
- Inference attacks through encrypted inputs are a documented concern: `docs/smart_contracts/acl/acl_examples.md:109` - `Failing to perform this verification can expose the system to inference attacks where malicious actors attempt to deduce private information.`.
- The dApp-side mitigation is the sender check: `examples/EncryptedERC20.sol:88` - `require(FHE.isSenderAllowed(amount));`.

### What they cannot learn

- They cannot recover plaintext from the handle alone; the ciphertext is held elsewhere: `docs/smart_contracts/architecture_overview/fhevm-components.md:55` - `Stores encrypted inputs, states, and outputs securely, either off-chain or in a dedicated on-chain database.`.
- They cannot get plaintext without ACL access, by design: `docs/smart_contracts/acl/README.md:5` - `The ACL is a permission management system designed to control who can access, compute on, or decrypt encrypted values in HTTPZ.`.
- Without ACL access even the holding contract cannot use a ciphertext: `docs/smart_contracts/acl/README.md:11` - `Encrypted data in HTTPZ is entirely confidential, meaning that without proper access control, even the contract holding the ciphertext cannot interact with it.`.
- They cannot forge the callback plaintext without the KMS signature: `lib/FHE.sol:9493` - `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`.
- The gateway is documented as verifying the KMS signature: `docs/smart_contracts/decryption/decrypt_details.md:9` - `independently verify the KMS signature during execution.`.
- They cannot use the user re-encryption path without ACL and a user signature: `test/fhevmjsMocked.ts:203` - `throw new Error('User is not authorized to reencrypt this handle!');`.

### Where the boundary is enforced

- The access boundary is the ACL call: `lib/FHE.sol:9449` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`.
- The ACL's own implementation is not attached; only the placeholder address exists: `fhevmTemp/addresses/ACLAddress.sol:5` - `address constant aclAdd = address(0);`.
- The integrity boundary is the KMS verifier interface: `lib/FHE.sol:35` - `function verifyDecryptionEIP712KMSSignatures(`.
- The KMS verifier implementation is not attached; the deployment task shows it is a separately deployed contract: `tasks/taskDeploy.ts:86` - `const newImplem = await ethers.getContractFactory('DecryptionOracle', deployer);`.
- The callback caller is not enforced in the attached examples; only the signature check is: `examples/TestAsyncDecrypt.sol:113` - `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`.
- In the mocked environment, the ACL check is done by the harness, not by the oracle: `test/asyncDecrypt.ts:141` - `handles.map(async (handle: string) => acl.isAllowedForDecryption(handle)),`.

### Important boundary caveat

The claim "an attacker cannot request decryption of another user's handle" depends on the ACL implementation reverting in `allowForDecryption` when the caller is not authorized. That implementation is not in the attached working set. The attached code only shows the call site and the documented intent. The example's fake-handle request says it should revert: `examples/TestAsyncDecrypt.sol:108` - `/// @dev This should revert because the previous ebool is not honestly obtained`. But the corresponding tests are skipped in mocked mode, so the behavior is not demonstrated in the attached tests.

---

## 5. What I could not read or find

- The ACL implementation, DecryptionOracle implementation, Gateway implementation and KMSVerifier implementation are not attached. Only interfaces and placeholder addresses are present: `fhevmTemp/addresses/DecryptionOracleAddress.sol:5` - `address constant DECRYPTION_ORACLE_ADDRESS = address(0);`.
- Those contracts come from `node_modules` in the test setup: `hardhat.config.ts:54` - `const sourceDir = path.resolve(__dirname, 'node_modules/@fhevm/core-contracts/contracts');`.
- They are copied into the temporary directory: `hardhat.config.ts:62` - `fs.copySync(sourceDir3, destinationDir3, { dereference: true });`.
- `GatewayCaller` is not attached; only the docs refer to it: `docs/smart_contracts/decryption/decrypt.md:18` - `Decryption in HTTPZ is an asynchronous process that involves the Gateway and Key Management System (KMS).`.
- `onlyGateway` is not attached as source; only the docs recommend it: `docs/smart_contracts/decryption/decrypt_details.md:64` - `Notice that the callback should be protected by the`.
- `maxTimestamp`, `msgValue` and `passSignaturesToCaller` are not in the attached implementation; the docs describe them: `docs/smart_contracts/decryption/decrypt_details.md:60` - `is the maximum timestamp after which the callback will not be able to receive the results of decryption`.
- The FHE keys, ciphertext storage backend and KMS signing internals are not attached; the docs only describe them at a high level: `docs/smart_contracts/architecture_overview/fhevm-components.md:55` - `Stores encrypted inputs, states, and outputs securely, either off-chain or in a dedicated on-chain database.`.

Why this matters: the handle-to-plaintext trace is complete only up to the interfaces. The actual confidentiality boundary (ACL) and the actual proof verification (KMS verifier) are external contracts whose source is not in the working set, so their enforcement cannot be proven from the attached content.

---

## 6. Change

No code change is needed for this mission; it is a read-only trace. If the goal were hardening (inference, not requested), the minimal patch plan would be: add an `onlyGateway`-style caller check to callbacks, add a consumed-request guard in `checkSignatures`, and bind `requestID` and the callback selector into the KMS-signed payload.