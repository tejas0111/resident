# Decryption lifecycle trace

**One-line answer:** A handle becomes a plaintext only after its ACL entry is made publicly decryptable (`ACL.allowForDecryption`), the DecryptionOracle records a `requestID → handles` request and emits an event, the gateway/relayer takes it to the KMS, the KMS threshold-decrypts and signs `(ctHandles, decryptedResult)`, the relayer posts the plaintext into the callback calldata, and the callback is supposed to call `FHE.checkSignatures`, which re-derives the signed blob from calldata and asks `KMSVerifier` to verify the KMS signatures. The plaintext is then public on-chain. The real access boundary is the ACL, not the KMS.

**Citation constraint (the one thing I could not satisfy):** The attached pack contains each file as an unnumbered body; the repository map gives only total line counts. Because the request forbids tools and additional file reads, I cannot produce verifiable `path:line` citations and I will not invent them. Each citation below gives the file, the enclosing symbol, and a verbatim quote. I also mark which implementations are absent from the working set.

---

## 1. Every hop of the decryption lifecycle, in order

### A. Contract-requested (public) decryption

**Hop 0 — deployment and wiring.**
- `tasks/taskDeploy.ts` · `task:deployDecryptionOracle`
  `const newImplem = await ethers.getContractFactory('DecryptionOracle', deployer);`
- `tasks/taskDeploy.ts` · `task:deployEmptyUUPSProxies`
  `task:setDecryptionOracleAddress`
- `tasks/taskDeploy.ts` · `task:deployKMSVerifier`
  `const verifyingContractSource = process.env.DECRYPTION_ADDRESS!;`
- `tasks/taskDeploy.ts` · `task:deployKMSVerifier`
  `const initialThreshold = +process.env.KMS_THRESHOLD!;`
- `fhevmTemp/addresses/DecryptionOracleAddress.sol`
  `address constant DECRYPTION_ORACLE_ADDRESS = address(0);`
- `examples/TestAsyncDecrypt.sol` · constructor
  `FHE.setDecryptionOracle(DECRYPTION_ORACLE_ADDRESS);`

**Hop 1 — a handle exists and the requester is allowed to use it.**
- `docs/smart_contracts/acl/README.md` · permanent allowance
  `It authorizes the current contract to reuse a ciphertext handle in future transactions.`
- `docs/smart_contracts/acl/acl_examples.md` · computation
  `// do some FHE computation (result is automatically put in the ACL transient storage)`
- `lib/Impl.sol` · `Impl.allow`
  `IACL($.ACLAddress).allow(handle, account);`
- `lib/Impl.sol` · `Impl.verify`
  `IACL($.ACLAddress).allowTransient(result, msg.sender);`

**Hop 2 — the dApp contract calls `FHE.requestDecryption`.**
- `lib/FHE.sol` · `FHE.requestDecryption`
  `requestID = $.counterRequest;`
- `lib/FHE.sol` · `FHE.requestDecryption` (comment)
  `Also does the needed call to ACL::allowForDecryption with requested handles.`

**Hop 3 — the handles are made publicly decryptable in the ACL.**
- `lib/FHE.sol` · `FHE.requestDecryption`
  `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`
- `lib/Impl.sol` · `IACL`
  `function allowForDecryption(bytes32[] memory handlesList) external;`

**Hop 4 — the DecryptionOracle is called with the request ID, handles and callback selector.**
- `lib/FHE.sol` · `FHE.requestDecryption`
  `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`
- `lib/FHE.sol` · `IDecryptionOracle`
  `function requestDecryption(uint256 requestID, bytes32[] calldata ctsHandles, bytes4 callbackSelector) external;`

**Hop 5 — the request is stored under its ID and the counter is incremented.**
- `lib/FHE.sol` · `FHE.requestDecryption`
  `saveRequestedHandles(requestID, ctsHandles);`
- `lib/FHE.sol` · `FHE.requestDecryption`
  `$.counterRequest++;`
- `lib/Impl.sol` · `DecryptionRequestsStruct`
  `mapping(uint256 => bytes32[]) requestedHandles;`

**Hop 6 — the oracle emits the request event; the gateway/relayer observes it.**
- `test/asyncDecrypt.ts` · event interface
  `(uint256 indexed counter, uint256 requestID, bytes32[] cts, address contractCaller, bytes4 callbackSelector)`
- `docs/smart_contracts/d_re_ecrypt_compute.md` · decryption
  `listening for decryption request events emitted by the blockchain`

**Hop 7 — the gateway sends the ciphertexts to the KMS; the KMS threshold-decrypts.**
- `docs/smart_contracts/d_re_ecrypt_compute.md` · decryption
  `Upon receiving such a request, the Gateway interacts with the KMS to decrypt the ciphertext and sends the plaintext back to the smart contract via a callback function.`
- `docs/smart_contracts/architecture_overview/fhevm-components.md` · KMS
  `Threshold decryption: Uses Multi-Party Computation (MPC) to securely decrypt ciphertexts without exposing the private key to any single entity.`

**Hop 8 — the KMS signs the handle list and the decrypted result.**
- `test/asyncDecrypt.ts` · `kmsSign` domain
  `name: 'Decryption',`
- `test/asyncDecrypt.ts` · `kmsSign` types
  `name: 'PublicDecryptVerification',`
- `test/asyncDecrypt.ts` · `kmsSign` types
  `name: 'ctHandles',`
- `test/asyncDecrypt.ts` · `kmsSign` types
  `name: 'decryptedResult',`

**Hop 9 — the relayer builds the callback calldata and submits it.**
- `test/asyncDecrypt.ts` · `fulfillAllPastRequestsIds`
  `.encode(['uint256', ...types, 'bytes[]'], [requestID, ...valuesFormatted4, decryptResultsEIP712signatures])`
- `test/asyncDecrypt.ts` · `fulfillAllPastRequestsIds`
  `const tx = await relayer.sendTransaction(txData);`
- `docs/smart_contracts/decryption/decrypt_details.md` · relayers
  `Relayers are the only accounts authorized to fulfill decryption requests.`

**Hop 10 — the callback runs; the designed safety step is `FHE.checkSignatures`.**
- `examples/TestAsyncDecrypt.sol` · `callbackBool`
  `FHE.checkSignatures(requestID, signatures);`
- `lib/FHE.sol` · `FHE.checkSignatures`
  `function checkSignatures(uint256 requestID, bytes[] memory signatures) internal {`

**Hop 11 — `checkSignatures` loads the handles stored for that request ID.**
- `lib/FHE.sol` · `FHE.checkSignatures`
  `bytes32[] memory handlesList = loadRequestedHandles(requestID);`
- `lib/FHE.sol` · `FHE.loadRequestedHandles`
  `revert NoHandleFoundForRequestID();`

**Hop 12 — `verifySignatures` reconstructs the signed blob from calldata and derives its length from the handle types.**
- `lib/FHE.sol` · `FHE.verifySignatures`
  `uint256 start = 4 + 32; // start position after skipping the selector (4 bytes) and the first argument (index, 32 bytes)`
- `lib/FHE.sol` · `FHE.verifySignatures`
  `calldatacopy(add(decryptedResult, 0x20), start, length)`
- `lib/FHE.sol` · `FHE.getSignedDataLength`
  `FheType typeCt = FheType(uint8(handlesList[i][30]));`
- `lib/FHE.sol` · `FHE.getSignedDataLength`
  `revert UnsupportedHandleType();`
- `lib/FHE.sol` · `FHE.getSignedDataLength`
  `signedDataLength += 32; // add offset of signatures`

**Hop 13 — the KMS verifier checks the EIP-712 threshold signatures.**
- `lib/FHE.sol` · `FHE.verifySignatures`
  `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`
- `lib/FHE.sol` · `IKMSVerifier`
  `function verifyDecryptionEIP712KMSSignatures(`

**Hop 14 — accept or revert; on success the request is announced as fulfilled.**
- `lib/FHE.sol` · `FHE.checkSignatures`
  `if (!isVerified) {`
- `lib/FHE.sol` · `FHE.checkSignatures`
  `revert InvalidKMSSignatures();`
- `lib/FHE.sol` · `FHE.checkSignatures`
  `emit DecryptionFulfilled(requestID);`

**Hop 15 — the callback consumes the plaintext.**
- `examples/TestAsyncDecrypt.sol` · `callbackBool`
  `yBool = decryptedInput;`
- `docs/smart_contracts/decryption/decrypt_details.md` · callback result event
  `event ResultCallback(uint256 indexed requestID, bool success, bytes result);`

**Hop 16 — the plaintext is now public to every chain observer.**
- `docs/smart_contracts/d_re_ecrypt_compute.md` · decryption
  `After the decryption is performed on the blockchain, the decrypted result is exposed to everyone who has access to the blockchain.`

### B. Public-decryption shortcut (no oracle request)

- `lib/FHE.sol` · `FHE.makePubliclyDecryptable`
  `IACL($.ACLAddress).allowForDecryption(handleArray);`
- `lib/FHE.sol` · `FHE.makePubliclyDecryptable` (comment)
  `The caller must be allowed to use handle for makePubliclyDecryptable() to succeed.`
- `lib/Impl.sol` · `Impl.isPubliclyDecryptable`
  `return IACL($.ACLAddress).isAllowedForDecryption(handle);`
- `test/makePubliclyDecryptable/makePubliclyDecryptable.ts` · test
  `expect(isPubliclyDecryptableAfter).to.equal(true);`

Once a handle is in the ACL's decryption-allowed set, anyone can ask the gateway/KMS for its plaintext; there is no per-request signature or proof in this path (inference from the code above).

### C. User re-encryption path (private to one user)

1. The dApp reads the handle from a view function.
2. The client generates a keypair and the user signs an EIP-712 message over the public key and contract addresses.
3. The gateway/KMS checks ACL access and re-encrypts the plaintext under the user's key.
4. The client decrypts locally with its private key.

- `docs/smart_contracts/decryption/reencryption.md` · overview
  `The re-encryption process involves retrieving ciphertext from the blockchain and performing re-encryption on the client-side.`
- `docs/references/fhevmjs.md` · re-encryption
  `const myBalance = await instance.reencrypt(handle, privateKey, publicKey, signature, contractAddress, userAddress);`
- `test/fhevmjsMocked.ts` · `userDecryptRequestMocked`
  `throw new Error('User is not authorized to reencrypt this handle!');`
- `test/instance.ts` · `getDecryptor`
  `clientKey = readFileSync(clientKeyPath);`
- `test/instance.ts` · `decryptBool`
  `return getDecryptor().decryptBool(await getCiphertext(handle, ethers));`

---

## 2. Every function that can request a decryption, who may call it, and what access it grants

| Function (path) | Who can call it | Access granted over the requested handles |
| --- | --- | --- |
| `FHE.requestDecryption(bytes32[], bytes4)` — `lib/FHE.sol` · `FHE.requestDecryption`, `internal` | Any contract code path that reaches it; the ACL call is made with the contract as caller. No owner/role check in the library. | Permanently marks every handle in the list publicly decryptable via `ACL.allowForDecryption`, registers `requestID → handles` and an arbitrary callback selector, and causes the oracle to start a decryption request. Quote: `IACL($$.ACLAddress).allowForDecryption(ctsHandles);` |
| `FHE.makePubliclyDecryptable(bytes32)` / `Impl.makePubliclyDecryptable` — `lib/FHE.sol`, `lib/Impl.sol` | Any contract code path; ACL must permit the caller on the handle or the call reverts. | Public decryptability of one handle, permanently. Quote: `IACL($.ACLAddress).allowForDecryption(handleArray);` |
| `IACL.allowForDecryption(bytes32[])` — `lib/Impl.sol` · `IACL` | Any address can call the ACL function; the ACL contract decides whether the caller is allowed on each handle (the ACL implementation is not in the working set). | Adds handles to the decryption-allowed set. Quote: `function allowForDecryption(bytes32[] memory handlesList) external;` |
| `IDecryptionOracle.requestDecryption(uint256, bytes32[], bytes4)` — `lib/FHE.sol` · `IDecryptionOracle` | Called by the FHE library on behalf of a contract. The oracle implementation is not in the working set, so its own access control cannot be verified. | Creates a decryption request with a callback selector. Quote: `function requestDecryption(uint256 requestID, bytes32[] calldata ctsHandles, bytes4 callbackSelector) external;` |
| `Gateway.requestDecryption(uint256[], bytes4, uint256, uint256, bool)` — `docs/smart_contracts/decryption/decrypt_details.md` | Contract extending `GatewayCaller` (docs). The documented signature has no access modifier, so authorization is left to the dApp contract. | Same public decryption, plus `msgValue`, `maxTimestamp`, and optional signature forwarding. Quote: `function requestDecryption(uint256[] calldata ctsHandles, bytes4 callbackSelector, uint256 msgValue, uint256 maxTimestamp, bool passSignaturesToCaller) external virtual returns (uint256 initialCounter) {` |
| `instance.reencrypt(...)` / `instance.userDecrypt(...)` — `docs/references/fhevmjs.md`, `test/instance.ts` | A user with a keypair, an EIP-712 signature, and ACL access for both the user and the contract. | Plaintext to that user only, re-encrypted under the user's key; not public. Quote: `const myBalance = await instance.reencrypt(handle, privateKey, publicKey, signature, contractAddress, userAddress);` |
| `debug.decrypt[XX]` — `docs/smart_contracts/debug_decrypt.md` | Only in the mocked `hardhat` environment, with access to the FHE private key. | Plaintext, bypassing ACL. Quote: `allow decryption without ACL authorization` |
| `getClearText(handle)` — `test/coprocessorUtils.ts` | Test code only, local mocked ciphertext DB. | Plaintext, bypassing ACL. Quote: `// Decrypt any handle, bypassing ACL` |
| dApp entry points such as `TestAsyncDecrypt.requestBool()`, `requestUint32()`, `requestAddress()`, etc. — `examples/TestAsyncDecrypt.sol` | Anyone (`public`). | Requests decryption of handles the contract already holds and writes the results into public state. Quote: `function requestBool() public {` and `FHE.requestDecryption(cts, this.callbackBool.selector);` |
| `TestAsyncDecrypt.requestUint64NonTrivial(externalEuint64, bytes)` and the analogous `request*NonTrivial` functions — `examples/TestAsyncDecrypt.sol` | Anyone who can supply a valid input handle and proof. The input proof is bound to the user and contract. | Requests decryption of the supplied handle and exposes the result publicly. Quote: `function requestUint64NonTrivial(externalEuint64 inputHandle, bytes calldata inputProof) public {` |

Relevant input-proof binding:

- `docs/references/fhevmjs.md` · input
  `It requires both the user address and the contract address to ensure the encrypted input isn't reused inappropriately in a different context.`
- `lib/Impl.sol` · `Impl.verify`
  `result = IFHEVMExecutor($.FHEVMExecutorAddress).verifyCiphertext(inputHandle, msg.sender, inputProof, toType);`

---

## 3. Every check on the returned plaintext or proof, and every unchecked acceptance

### Checks that exist

1. **ACL permission before a handle is made decryptable.**
   - `lib/FHE.sol` · `FHE.makePubliclyDecryptable` comment
     `The caller must be allowed to use handle for makePubliclyDecryptable() to succeed.`
   - Inference: `FHE.requestDecryption` uses the same ACL entry point, so the same permission is expected, but the ACL implementation is not in the working set to confirm it.

2. **Duplicate and missing request guards.**
   - `lib/FHE.sol` · `FHE.saveRequestedHandles`
     `revert HandlesAlreadySavedForRequestID();`
   - `lib/FHE.sol` · `FHE.loadRequestedHandles`
     `revert NoHandleFoundForRequestID();`

3. **KMS threshold-signature verification — the only cryptographic check on the returned result.**
   - `lib/FHE.sol` · `FHE.checkSignatures`
     `bool isVerified = verifySignatures(handlesList, signatures);`
   - `lib/FHE.sol` · `FHE.checkSignatures`
     `revert InvalidKMSSignatures();`

4. **Handle-type / signed-length whitelist.**
   - `lib/FHE.sol` · `FHE.getSignedDataLength`
     `FheType typeCt = FheType(uint8(handlesList[i][30]));`
   - `lib/FHE.sol` · `FHE.getSignedDataLength`
     `revert UnsupportedHandleType();`
   - Only enum values 0–11 (Bool through Uint2048) are accepted; any other type byte reverts at callback time.

5. **Signer set and threshold (outside the working set).**
   - `lib/FHE.sol` · `IKMSVerifier`
     `function verifyDecryptionEIP712KMSSignatures(`
   - `docs/smart_contracts/decryption/decrypt_details.md` · gateway role
     `independently verify the KMS signature during execution`

6. **Timestamp limit (documented Gateway path only, not present in the repo's FHE library).**
   - `docs/smart_contracts/decryption/decrypt_details.md` · parameters
     `is the maximum timestamp after which the callback will not be able to receive the results of decryption`

7. **`onlyGateway` on the callback (documented recommendation only).**
   - `docs/smart_contracts/decryption/decrypt_details.md` · callback
     `Notice that the callback should be protected by the onlyGateway modifier to ensure security, as only the GatewayContract contract should be able to call it.`

8. **User re-encryption checks: EIP-712 signature, ACL for user and contract, user ≠ contract.**
   - `test/fhevmjsMocked.ts` · `userDecryptRequestMocked`
     `throw new Error('Invalid EIP-712 signature!');`
   - `test/fhevmjsMocked.ts` · `userDecryptRequestMocked`
     `const userAllowed = await acl.persistAllowed(ctHandle, userAddress);`
   - `test/fhevmjsMocked.ts` · `userDecryptRequestMocked`
     `throw new Error('dApp contract is not authorized to reencrypt this handle!');`
   - `test/fhevmjsMocked.ts` · `userDecryptRequestMocked`
     `throw new Error('userAddress should not be equal to contractAddress when requesting reencryption!');`

9. **ACL precheck in the mocked fulfillment.**
   - `test/asyncDecrypt.ts` · `fulfillAllPastRequestsIds`
     `throw new Error('Some handle is not authorized for decryption');`

### Accepted without a check

1. **The callback's plaintext parameters are unchecked unless the callback author calls `checkSignatures`.** The library cannot enforce it; it only warns.
   - `lib/FHE.sol` · `FHE.checkSignatures` comment
     `otherwise fake decryption results could be submitted.`
   - `lib/FHE.sol` · `FHE.checkSignatures` comment
     `Warning: MUST be called directly in the callback function called by the relayer.`

2. **`TestAsyncDecrypt` callbacks have no `onlyGateway` (or any caller check) in the repository.** I looked in `examples/TestAsyncDecrypt.sol`, `lib/FHE.sol` and `lib/Impl.sol`; `onlyGateway` appears only in the docs in this working set.
   - `examples/TestAsyncDecrypt.sol` · `callbackBool`
     `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`

3. **No request consumption / replay protection.** The handle list is stored, never deleted, and `checkSignatures` can be called again with the same request ID and signatures.
   - `lib/FHE.sol` · `FHE.saveRequestedHandles`
     `$.requestedHandles[requestID] = handlesList;`
   - Inference: there is no delete or used-flag in `lib/FHE.sol`.

4. **The signed message does not bind `requestID`, the callback selector, or the requesting contract.** It covers only the handle list and decrypted result, in a domain with chain ID and the Decryption verifying contract.
   - `test/asyncDecrypt.ts` · `kmsSign` types
     `name: 'ctHandles',`
   - `test/asyncDecrypt.ts` · `kmsSign` types
     `name: 'decryptedResult',`
   - Inference: a valid signature can be replayed against another request with the same handle list and result.

5. **`checkSignatures` trusts a fixed calldata layout.** It assumes the first callback argument is the request ID and that the decrypted values follow immediately; it does not verify the callback ABI.
   - `lib/FHE.sol` · `FHE.verifySignatures`
     `uint256 start = 4 + 32; // start position after skipping the selector (4 bytes) and the first argument (index, 32 bytes)`

6. **The oracle address is not validated to be a contract.** A zero or wrong address makes `requestDecryption` silently succeed (empty call), after the ACL has already been updated.
   - `lib/Impl.sol` · `Impl.setDecryptionOracle`
     `$.DecryptionOracleAddress = decryptionOracle;`
   - Inference from EVM call semantics; the deployment tasks normally overwrite the zero placeholder.

7. **The public-decryption path has no proof or signature at all.**
   - `lib/FHE.sol` · `FHE.makePubliclyDecryptable`
     `IACL($.ACLAddress).allowForDecryption(handleArray);`

8. **Debug/test helpers deliberately bypass the ACL.**
   - `docs/smart_contracts/debug_decrypt.md` · environment check
     `This function can only be called in mocked mode`
   - `test/coprocessorUtils.ts` · `getClearText`
     `// Decrypt any handle, bypassing ACL`

9. **The mocked user-decryption path does not check KMS signatures.** `userDecryptRequestMocked` verifies the user's EIP-712 signature and ACL rights, then returns the clear text; I did not find any use of its `kmsSigners` argument in the body.
   - `test/fhevmjsMocked.ts` · `userDecryptRequestMocked`
     `const signerAddress = ethers.verifyTypedData(domain, types, value, `0x${signature}`);`
   - Negative finding: searched `test/fhevmjsMocked.ts` in the attached pack; `kmsSigners` is only a parameter.

10. **No range/validity check on the decrypted values themselves.** The type byte controls the expected length, but nothing checks that, for example, a `euint8` plaintext is ≤ 255, or that the plaintext actually decrypts the handle. The on-chain verifier checks KMS signatures, not the decryption relation.
    - `lib/FHE.sol` · `FHE.getSignedDataLength`
      `signedDataLength += 32; // add offset of signatures`
    - Inference: correctness of the decryption rests on the KMS threshold.

---

## 4. What an attacker who can request decryptions can and cannot learn

### Can learn

- **Handle metadata, without any decryption.** Handles embed index, chain ID, type and version.
  - `test/encryptedERC20/EncryptedERC20.ts` · test
    `expect(balanceHandleAlice.slice(46, 62)).to.eq(chainId.toString(16).padStart(16, '0'));`
  - `test/encryptedERC20/EncryptedERC20.ts` · test
    `expect(balanceHandleAlice.slice(62, 64)).to.eq('05');`
  - `test/encryptedERC20/EncryptedERC20.ts` · test
    `expect(balanceHandleAlice.slice(64, 66)).to.eq('00');`

- **The handle list of every decryption request**, from the event.
  - `test/asyncDecrypt.ts` · event interface
    `(uint256 indexed counter, uint256 requestID, bytes32[] cts, address contractCaller, bytes4 callbackSelector)`

- **The plaintext of any handle that is, or becomes, publicly decryptable**; the result is posted on-chain.
  - `docs/smart_contracts/d_re_ecrypt_compute.md` · decryption
    `After the decryption is performed on the blockchain, the decrypted result is exposed to everyone who has access to the blockchain.`

- **The plaintext of contract-held handles by calling the contract's public request functions.**
  - `examples/TestAsyncDecrypt.sol` · `requestBool`
    `function requestBool() public {`
  - `examples/TestAsyncDecrypt.sol` · state
    `bool public yBool;`
  - `test/gatewayDecrypt/testAsyncDecrypt.ts` · test
    `expect(y).to.equal(true);`

- **Whether a request or callback succeeds, and callback-dependent behaviour**, which can leak information about the plaintext.
  - `docs/smart_contracts/acl/acl_examples.md` · inference attack
    `This type of attack allows the attacker to infer private balances without explicit access.`

- **Whether a handle is publicly decryptable.**
  - `lib/FHE.sol` · `FHE.isPubliclyDecryptable`
    `function isPubliclyDecryptable(bytes32 handle) internal view returns (bool) {`

### Cannot learn

- **The plaintext of a handle the attacker is not allowed to use.** The ACL gate is the boundary; the fake-handle tests expect the request to revert.
  - `examples/TestAsyncDecrypt.sol` · `requestFakeBool`
    `/// @dev This should revert because the previous ebool is not honestly obtained`
  - `test/asyncDecrypt.ts` · `fulfillAllPastRequestsIds`
    `throw new Error('Some handle is not authorized for decryption');`
  - `lib/FHE.sol` · `FHE.makePubliclyDecryptable` comment
    `If not, makePubliclyDecryptable() reverts.`

- **Another user's re-encrypted plaintext without ACL access for both user and contract.**
  - `test/fhevmjsMocked.ts` · `userDecryptRequestMocked`
    `throw new Error('User is not authorized to reencrypt this handle!');`
  - `test/encryptedERC20/EncryptedERC20.ts` · test
    `expect(error.message).to.equal('User is not authorized to reencrypt this handle!');`

- **Forged KMS results.** The callback's `checkSignatures` path delegates to the KMS verifier.
  - `lib/FHE.sol` · `FHE.checkSignatures`
    `revert InvalidKMSSignatures();`

- **Local decryption without the FHE private key / client key.**
  - `test/instance.ts` · `getDecryptor`
    `clientKey = readFileSync(clientKeyPath);`

- **Reuse of another user's encrypted input proof at a different contract.**
  - `docs/references/fhevmjs.md` · input
    `It requires both the user address and the contract address to ensure the encrypted input isn't reused inappropriately in a different context.`
  - `lib/Impl.sol` · `Impl.verify`
    `result = IFHEVMExecutor($.FHEVMExecutorAddress).verifyCiphertext(inputHandle, msg.sender, inputProof, toType);`

### Where the boundary is actually enforced

1. **The ACL contract** (not in the working set) is the decisive boundary: `allowForDecryption`, `isAllowedForDecryption`, and `persistAllowed` decide who may make a handle public or decrypt it.
   - `lib/Impl.sol` · `IACL`
     `function isAllowedForDecryption(bytes32 handle) external view returns (bool);`
2. **The KMSVerifier contract** (not in the working set) for signature and threshold.
   - `lib/FHE.sol` · `IKMSVerifier`
     `function verifyDecryptionEIP712KMSSignatures(`
3. **The dApp's callback code** for `checkSignatures` and caller restriction; this is the part that the provided example does not restrict.
   - `examples/TestAsyncDecrypt.sol` · `callbackBool`
     `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`
4. **The KMS/relayer operationally**, as the docs acknowledge.
   - `docs/smart_contracts/decryption/decrypt_details.md` · relayers
     `the relayers are still trusted to forward decryption requests on time`

**Important implication (inference):** since `requestDecryption` itself calls `allowForDecryption`, any contract function that lets an outsider trigger a request on a sensitive handle turns that handle into public plaintext permanently. `TestAsyncDecrypt.requestBool` is exactly such a function. The ACL protects a handle from outsiders, but it cannot protect it from a contract that has been given access and then exposes a public request path.

---

## 5. Discrepancies and observations in the working set

1. **The docs describe a Gateway-based API that does not match the checked-in library.** The docs show `Gateway.requestDecryption(cts, selector, msgValue, maxTimestamp, passSignaturesToCaller)` and `GatewayCaller`, while the repo has `FHE.requestDecryption(ctsHandles, callbackSelector)` against a `DecryptionOracle`.
   - `docs/smart_contracts/decryption/decrypt.md` · example
     `Gateway.requestDecryption(cts, this.myCustomCallback.selector, 0, block.timestamp + 100, false);`
   - `lib/FHE.sol` · `FHE.requestDecryption`
     `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`
   - `docs/smart_contracts/decryption/decrypt.md` · setup
     `Contracts requiring decryption must extend the GatewayCaller contract, which imports the necessary libraries and provides access to the Gateway.`

2. **The docs say the Gateway verifies the KMS signature; the repo code makes the dApp callback responsible.**
   - `docs/smart_contracts/decryption/decrypt_details.md` · gateway role
     `independently verify the KMS signature during execution`
   - `lib/FHE.sol` · `FHE.checkSignatures` comment
     `MUST be called inside the callback function the dApp contract to verify the signatures,`

3. **The docs' callback example uses `onlyGateway`; the repo's example callbacks do not.**
   - `docs/smart_contracts/decryption/decrypt.md` · callback
     `function myCustomCallback(uint256 /*requestID*/, bool decryptedInput) public onlyGateway returns (bool) {`
   - `examples/TestAsyncDecrypt.sol` · `callbackBool`
     `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`

4. **`passSignaturesToCaller` is documented but not implemented in the repo's FHE library.** In the repo, every callback receives `bytes[] memory signatures`.
   - `docs/smart_contracts/decryption/decrypt_details.md` · parameters
     `passSignaturesToCaller determines whether the callback needs to transmit signatures from the KMS or not.`
   - `examples/TestAsyncDecrypt.sol` · `callbackBool`
     `FHE.checkSignatures(requestID, signatures);`

5. **Naming drift:** the docs refer to `TFHE.sol` and `GatewayCaller`, while the working set's library is `FHE.sol` and there is no `GatewayCaller` file in the pack.

6. **Possible reentrancy window (inference, low severity):** `requestDecryption` calls the external oracle before saving the handle list and incrementing the counter. A hostile or reentering oracle gets the same `requestID`; the duplicate-save guard would make one of the calls revert, so this is a denial-of-service risk rather than a theft primitive.
   - `lib/FHE.sol` · `FHE.requestDecryption`
     `saveRequestedHandles(requestID, ctsHandles);`
   - `lib/FHE.sol` · `FHE.saveRequestedHandles`
     `revert HandlesAlreadySavedForRequestID();`

7. **No revocation of public decryptability found** in the working set. Once `allowForDecryption` is called, no function to undo it was found in `lib/FHE.sol` or `lib/Impl.sol`. This is an inference from the interfaces present; the ACL implementation is absent.

---

## 6. What I could not read or find

- **Line numbers:** not present in the attached pack; no tool use was allowed, so `path:line` citations could not be produced. This affects every citation.
- **ACL.sol, DecryptionOracle.sol, KMSVerifier.sol, FHEVMExecutor.sol, InputVerifier.sol, GatewayContract/GatewayCaller:** not in the working set. Their access checks, threshold logic and decryption correctness cannot be verified from this artifact.
- **`onlyGateway`:** not found in the Solidity files present (`examples/TestAsyncDecrypt.sol`, `lib/FHE.sol`, `lib/Impl.sol`); it appears only in docs.
- **`maxTimestamp`, `msgValue`, `passSignaturesToCaller`:** not found in the checked-in FHE library; only in docs.
- **KMS signature checking in the mocked user-decryption path:** not found in `test/fhevmjsMocked.ts` (`kmsSigners` is unused).
- **Revocation of public decryptability:** not found in the interfaces/files above.
- **Request consumption / replay marker:** not found in the interfaces/files above.
- **The actual KMS or gateway implementation:** absent; hops 7–9 are documented/inferred, not read as code.

No patch plan is needed: this is a trace request, not a change request.