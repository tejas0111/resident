# Trace: how FHEVM decides who may use a ciphertext handle

## Bottom line

In this working set the access-control decision is **not made by the Solidity library**. `lib/FHE.sol` and `lib/Impl.sol` forward every handle to one of four external authorities:

1. **FHEVMExecutor** – verifies/mints handles for encrypted inputs and computes new handles (`fheAdd`, `cast`, `select`, `fheRand`, `trivialEncrypt`, …).
2. **ACL** – stores allowances (`allow`, `allowTransient`, `allowForDecryption`) and answers `isAllowed`.
3. **InputVerifier** – validates the input proof that binds a user handle to `msg.sender`, the contract and the chain.
4. **KMSVerifier / DecryptionOracle** – gate public decryption and re-encryption.

The ACL, executor and verifier *implementations* are **not part of this working set** (they are pulled from `@fhevm/core-contracts` into `fhevmTemp/contracts` at test time). So the actual line that rejects an unauthorized user cannot be cited from here; what can be cited is the interface contract, the library forwarding code, the documented semantics, and the mock/SDK checks that do reject.

---

## Evidence scope and limits

- The working set is the `fhevm-solidity` library repository, not the full node. The ACL/executor sources are copied from a dependency during tests:
  - `hardhat.config.ts:80-110` - `const sourceDir = path.resolve(__dirname, 'node_modules/@fhevm/core-contracts/contracts');`
  - `hardhat.config.ts:80-110` - `fs.copySync(sourceDir, destinationDir, { dereference: true });`
  - `package.json:40-55` - `"@fhevm/core-contracts": "^0.7.0-8",`
- Address stubs only:
  - `fhevmTemp/addresses/ACLAddress.sol:5` - `address constant aclAdd = address(0);`
- The request forbids tools, so exact line numbers in the very long generated `lib/FHE.sol` (9,603 lines) and in long docs could not be verified. Citations to short files (`config/FHEVMConfig.sol`, `docs/smart_contracts/acl/README.md`, the ACL tail of `lib/Impl.sol`) are exact; ranges marked *(approx.)* are counted from the unnumbered text and the quote is unique, so it can be located by search. Every quote below is verbatim from the working set.

---

## 1. The access-control lifecycle, hop by hop

### H1. Trust anchor: the ACL address is configured

- `config/FHEVMConfig.sol:18` - `ACLAddress: 0xFee8407e2f5e3Ee68ad77cAE98c434e637f516e5,`
- `examples/FHEVMConfig.sol:24` - `ACLAddress: aclAdd,` (test config; `aclAdd` is `address(0)` per `fhevmTemp/addresses/ACLAddress.sol:5`)
- `lib/Impl.sol:400-600 (approx.)` - `$.ACLAddress = fhevmConfig.ACLAddress;`

All later ACL calls go through this address stored in the fixed-slot `FHEVMConfigStruct` (slot `0xed8d60e3...`).

### H2. A handle enters the system

Handles are created by FHEVMExecutor. In this repository the library entry points are:

**(a) Encrypted user input (the "honest" path for a user handle)**

- `lib/FHE.sol:8450-8700 (approx.)` - `return euint64.wrap(Impl.verify(externalEuint64.unwrap(inputHandle), inputProof, FheType.Uint64));`
- `lib/Impl.sol:670-690 (approx.)` - `result = IFHEVMExecutor($.FHEVMExecutorAddress).verifyCiphertext(inputHandle, msg.sender, inputProof, toType);`
- `lib/Impl.sol:670-690 (approx.)` - `IACL($.ACLAddress).allowTransient(result, msg.sender);`

So `fromExternal` both asks the executor to verify the ciphertext and then grants a transient ACL allowance for the result to the calling contract.

The proof itself is built client-side in the mocked SDK:

- `test/fhevmjsMocked.ts:430-500 (approx.)` - `name: 'InputVerification',`
- `test/fhevmjsMocked.ts:430-500 (approx.)` - `contractChainId: hostChainId,`

The EIP-712 message binds the ciphertext handles, the user address, the contract address and the chain id, and is signed by the coprocessor signers. This is what prevents an attacker from claiming somebody else's input ciphertext (inference: the real InputVerifier is not in the working set).

**(b) Trivial encryption**

- `lib/FHE.sol:8450-8700 (approx.)` - `return euint64.wrap(Impl.trivialEncrypt(uint256(value), FheType.Uint64));`
- `lib/Impl.sol:690-720 (approx.)` - `result = IFHEVMExecutor($.FHEVMExecutorAddress).trivialEncrypt(value, toType);`

**(c) Homomorphic result**

- `lib/Impl.sol:690-720 (approx.)` - `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheAdd(lhs, rhs, scalarByte);`
- `lib/FHE.sol:690-720 (approx.)` - `return euint8.wrap(Impl.add(euint8.unwrap(a), euint8.unwrap(b), false));`

For (b) and (c), the library does **not** grant anything itself; the executor is documented as doing it automatically:

- `docs/smart_contracts/acl/acl_examples.md:95-140 (approx.)` - `Some functions automatically grant transient allowances to the calling contract, simplifying workflow. These include:`
- `docs/smart_contracts/acl/acl_examples.md:95-140 (approx.)` - `TFHE.add()`, `TFHE.select()`

### H3. Explicit widening of access

- `lib/Impl.sol:754-756` - `IACL($.ACLAddress).allowTransient(handle, account);`
- `lib/Impl.sol:765-767` - `IACL($.ACLAddress).allow(handle, account);`
- `lib/Impl.sol:776-780` - `IACL($.ACLAddress).allowForDecryption(handleArray);`
- `lib/FHE.sol:8650-9350 (approx.)` - `Impl.allow(euint64.unwrap(value), address(this));`
- `lib/FHE.sol:8650-9350 (approx.)` - `Impl.allowTransient(euint64.unwrap(value), account);`

Documented semantics:

- `docs/smart_contracts/acl/README.md:22` - ``Configured using `TFHE.allow(ciphertext, address)`.`
- `docs/smart_contracts/acl/README.md:26` - ``Configured using `TFHE.allowTransient(ciphertext, address)`.`
- `docs/smart_contracts/acl/README.md:28` - `Stored in transient storage, reducing gas costs.`
- `docs/smart_contracts/acl/README.md:33` - ``TFHE.allowThis(ciphertext)` is shorthand for `TFHE.allow(ciphertext, address(this))`.`

### H4. Checking access

- `lib/Impl.sol:808-810` - `return IACL($.ACLAddress).isAllowed(handle, account);`
- `lib/FHE.sol:8650-9350 (approx.)` - `return Impl.isAllowed(euint64.unwrap(value), msg.sender);`
- `docs/smart_contracts/acl/README.md:56` - ``isAllowed`: Verifies if a specific address has permission.`
- `docs/smart_contracts/acl/README.md:57` - ``isSenderAllowed`: Simplifies checks for the current transaction sender.`

A dApp-level check:

- `examples/EncryptedERC20.sol:95-125 (approx.)` - `require(FHE.isSenderAllowed(amount));`

Re-encryption check (the concrete rejection in this working set):

- `test/fhevmjsMocked.ts:250-320 (approx.)` - `const userAllowed = await acl.persistAllowed(ctHandle, userAddress);`
- `test/fhevmjsMocked.ts:250-320 (approx.)` - `if (!userAllowed) { throw new Error('User is not authorized to reencrypt this handle!'); }`
- `test/fhevmjsMocked.ts:250-320 (approx.)` - `if (!contractAllowed) { throw new Error('dApp contract is not authorized to reencrypt this handle!'); }`

And the test that proves the rejection:

- `test/encryptedERC20/EncryptedERC20.ts:85-115 (approx.)` - `expect(error.message).to.equal('User is not authorized to reencrypt this handle!');`

### H5. Public decryption path

- `lib/FHE.sol:9330-9500 (approx.)` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`
- `lib/FHE.sol:9330-9500 (approx.)` - `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`
- `lib/FHE.sol:9330-9500 (approx.)` - `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`
- `lib/FHE.sol:9330-9500 (approx.)` - `revert InvalidKMSSignatures();`

The mocked relayer independently re-checks the ACL before fulfilling:

- `test/asyncDecrypt.ts:125-145 (approx.)` - `if (!allTrue(isAllowedForDec)) {`
- `test/asyncDecrypt.ts:125-145 (approx.)` - `throw new Error('Some handle is not authorized for decryption');`

### H6. Cleanup

- `lib/Impl.sol:787-789` - `IACL($.ACLAddress).cleanTransientStorage();`
- `lib/FHE.sol:8650-9350 (approx.)` - `Impl.cleanTransientStorageACL();`

Transient allowances are also cleared automatically at the end of the transaction by EIP-1153 semantics (documented at `docs/smart_contracts/acl/README.md:28`).

---

## 2. Every function that grants access, and the state it writes

| Function | Layer | Writes |
|---|---|---|
| `allowTransient(handle, account)` | `lib/Impl.sol:754-756`, wrapped in `lib/FHE.sol` | ACL **transient** storage (EIP-1153), per handle/account, cleared at end of tx |
| `allow(handle, account)` | `lib/Impl.sol:765-767` | ACL **persistent** storage (handle → account) |
| `allowThis(value)` | `lib/FHE.sol` (`Impl.allow(value, address(this))`) | Persistent allowance for the current contract |
| `makePubliclyDecryptable(handle)` | `lib/Impl.sol:776-780` | ACL "allowed for decryption" set (world-readable, no revoke exposed) |
| `requestDecryption(ctsHandles, selector)` | `lib/FHE.sol:9330-9500 (approx.)` | ACL "allowed for decryption" set for every requested handle, plus `DecryptionRequests` storage (`requestedHandles`, `counterRequest`) |
| `verify(inputHandle, proof, toType)` via `fromExternal` | `lib/Impl.sol:670-690 (approx.)` | Transient allowance for `msg.sender` |
| Executor operations (`trivialEncrypt`, `fheAdd`, `cast`, `select`, `fheRand`, …) | FHEVMExecutor (not in working set) | Per docs, transient allowance for the result to the caller (`docs/smart_contracts/acl/acl_examples.md:95-140`) |
| `setCoprocessor(config)` | `lib/Impl.sol:400-600 (approx.)` | `FHEVMConfigStruct` (ACL/executor/KMS/InputVerifier addresses), fixed slot |
| `cleanTransientStorage()` | `lib/Impl.sol:787-789` | **Revokes** transient ACL entries |

Interface constraints on these grants:

- `lib/Impl.sol:325-400 (approx.)` - `The caller must be allowed to use handle for allowTransient() to succeed.`
- `lib/Impl.sol:325-400 (approx.)` - `The Coprocessor contract can always allowTransient(), contrarily to allow().`
- `lib/Impl.sol:325-400 (approx.)` - `The caller must be allowed to use handle for allow() to succeed. If not, allow() reverts.`

---

## 3. Paths that consume a handle without checking, or that widen access

### 3.1 Consumed without any check *in this repository*

Every homomorphic wrapper consumes handles with no `isAllowed` call:

- `lib/Impl.sol:690-720 (approx.)` - `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheSub(lhs, rhs, scalarByte);`
- `lib/Impl.sol:690-720 (approx.)` - `result = IFHEVMExecutor($.FHEVMExecutorAddress).cast(ciphertext, toType);`
- `lib/Impl.sol:690-720 (approx.)` - `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheIfThenElse(control, ifTrue, ifFalse);`

**Assessment:** by itself this is *design* only if FHEVMExecutor checks operand ACL before computing. If it does not, it is a critical bug: results are auto-allowed to the caller, so an attacker could compute `eq(victimHandle, 0)` and decrypt the boolean. The executor source is not in the working set, so I cannot resolve it here. Evidence that the executor is expected to reject dishonest handles:

- `examples/TestAsyncDecrypt.sol:150-175 (approx.)` - `/// @dev This should revert because the previous ebool is not honestly obtained`

- `lib/FHE.sol:1-400 (approx.)` - `function isInitialized(ebool v) internal pure returns (bool) {` … `return ebool.unwrap(v) != 0;`

`isInitialized` is the only handle-validity test in the library; it checks nonzero, not ACL. Uninitialized handles are silently replaced by a trivial encryption of zero in every operator (e.g. `lib/FHE.sol:690-720 (approx.)` - `a = asEuint8(0);`). This masks developer mistakes rather than widening access; I classify it as design.

### 3.2 `requestDecryption` / `allowForDecryption`

- `lib/FHE.sol:9330-9500 (approx.)` - `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`

The library passes caller-chosen handles to the ACL with no check. Whether the ACL rejects handles the caller is not allowed for is **not visible**. Notably, the `IACL.allowForDecryption` declaration has *no* caller-restriction comment, unlike `allow`/`allowTransient`:

- `lib/Impl.sol:325-400 (approx.)` - `function allowForDecryption(bytes32[] memory handlesList) external;`

The `Impl.makePubliclyDecryptable` wrapper, however, claims the restriction:

- `lib/Impl.sol:770-780 (approx.)` - `The caller must be allowed to use handle for makePubliclyDecryptable() to succeed.`

**Assessment:** unresolved. If ACL does not check the caller per handle, anyone could publish anyone's ciphertext for decryption - a confidentiality bug. The interface comments conflict, and the enforcing code is absent.

### 3.3 Widenings that are documented design

- `allowTransient` to an arbitrary account: `docs/smart_contracts/acl/acl_examples.md:17-23 (approx.)` - `Ideal for passing encrypted values between functions or contracts during a transaction.`
- `allow` persistent to an arbitrary account: `docs/smart_contracts/acl/acl_examples.md:11-16 (approx.)` - `Permissions are saved in a dedicated ACL contract, making them available across transactions.`
- `allowThis`: `docs/smart_contracts/acl/README.md:33` - ``TFHE.allowThis(ciphertext)` is shorthand for `TFHE.allow(ciphertext, address(this))`.`
- `makePubliclyDecryptable`: global and permanent (no revoke function exists in `lib/FHE.sol`), documented as a feature at `docs/smart_contracts/acl/README.md:42-57`. Irreversibility is a design hazard, not a proven bug.
- Coprocessor privilege: `lib/Impl.sol:325-400 (approx.)` - `The Coprocessor contract can always allowTransient(), contrarily to allow().`
- EncryptedERC20 granting spender access to the allowance handle: `examples/EncryptedERC20.sol:180-200 (approx.)` - `FLE.allow(amount, spender);` - intended ERC-20 semantics (spender must see the allowance).

### 3.4 `cleanTransientStorage`

- `lib/Impl.sol:783-789 (approx.)` - `This function removes the transient allowances, which could be useful for integration with Account Abstraction`

The function is callable by any contract (no access check in the library). If the ACL clears the entire transaction's transient state, an arbitrary contract in the same transaction could grief others by wiping allowances. If it clears only the caller's entries, it is safe. **Unresolved** - ACL source absent. It is documented as an AA helper, so the global-clear interpretation may well be intended.

### 3.5 Decryption callbacks

- `examples/TestAsyncDecrypt.sol:90-120 (approx.)` - `function callbackBool(uint256 requestID, bool decryptedInput, bytes[] memory signatures) public returns (bool) {`
- `examples/TestAsyncDecrypt.sol:90-120 (approx.)` - `FHE.checkSignatures(requestID, signatures);`

The callbacks are public and have no `onlyGateway` modifier, although the docs recommend one:

- `docs/smart_contracts/decryption/decrypt_details.md:60-80 (approx.)` - `Notice that the callback should be protected by the `onlyGateway` modifier to ensure security`

What protects the example is the KMS signature check over the calldata-encoded decrypted result. There is no per-request "already fulfilled" marker in the library (inference from `lib/FHE.sol:9330-9500`: `checkSignatures` only loads handles and verifies signatures). Replay of the same valid callback is therefore possible; it rewrites the same plaintext values, so the impact is low, but a production callback should be `onlyGateway` and idempotent-guarded. I classify this as a hardening gap in example code, not a proven exploitable bug.

### 3.6 Test-only ACL bypasses (documented)

- `test/coprocessorUtils.ts:30-70 (approx.)` - `// Decrypt any handle, bypassing ACL`
- `test/coprocessorUtils.ts:30-70 (approx.)` - `// WARNING : only for testing or internal use`
- `docs/smart_contracts/debug_decrypt.md:20-50 (approx.)` - `The `debug.decrypt[XX]` functions allow decryption without ACL authorization`

These are explicitly non-production; the docs add `The `debug.decrypt[XX]` functions should not be used in production as they rely on private keys.`

### 3.7 Returning handles

- `examples/EncryptedERC20.sol:110-125 (approx.)` - `return balances[wallet];`

Any caller can read any wallet's handle, but a handle is only a reference; decryption still requires ACL. The handle itself is not secret - its structure is asserted in tests:

- `test/encryptedERC20/EncryptedERC20.ts:40-80 (approx.)` - `expect(balanceHandleAlice.slice(62, 64)).to.eq('05');`

Design, not a bug.

### 3.8 A real inconsistency worth flagging

`Impl.verify` grants the input handle only to `msg.sender` (the contract):

- `lib/Impl.sol:670-690 (approx.)` - `IACL($.ACLAddress).allowTransient(result, msg.sender);`

But the documented dApp pattern checks the *user*:

- `examples/EncryptedERC20.sol:95-125 (approx.)` - `require(FHE.isSenderAllowed(amount));`

Inside `transfer(address,euint64)` called from `transfer(address,bytes32,bytes)`, `msg.sender` is the user, not the contract. For the documented pattern to work, InputVerifier (or the ACL) must also grant the input handle to the user address embedded in the proof - the `verifyCiphertext` call only forwards `msg.sender`, so this must happen inside InputVerifier. **Inference**: InputVerifier grants the user. It cannot be verified here because InputVerifier is not in the working set. If it did not, the ERC-20 pattern would always revert - which the passing-looking tests contradict.

---

## 4. What an attacker controlling one contract call can and cannot do

### Can

- **See handles.** Handles are public `bytes32` values in storage, calldata, events and return data; the tests assert their layout (chainId, type byte, version byte) at `test/encryptedERC20/EncryptedERC20.ts:40-80 (approx.)` - `expect(balanceHandleAlice.slice(46, 62)).to.eq(chainId.toString(16).padStart(16, '0'));`
- **Pass someone else's handle as an argument** to any public function. Whether anything happens depends on the callee and on the executor/ACL checks.
- **Grant allowances for handles they already hold**, to any address, for the rest of the transaction (`allowTransient`) or forever (`allow`) - documented design (`docs/smart_contracts/acl/acl_examples.md:17-23`).
- **Widen to themselves only if a contract they control is already allowed** the handle (e.g. the victim sends it via `allowTransient` to that contract - which is the intended inter-contract flow).
- **Call public decryption requests** with arbitrary handles if ACL permits it (unresolved, §3.2).
- **Replay a valid decryption callback** (inference, §3.5).

### Cannot

- **Read the plaintext from a handle.** The handle is an opaque reference; `docs/smart_contracts/acl/README.md:7` - `The ACL is a permission management system designed to control who can access, compute on, or decrypt encrypted values in HTTPZ.`
- **Decrypt another user's handle without an ACL allowance.** Re-encryption is gated by `test/fhevmjsMocked.ts:250-320 (approx.)` - `const userAllowed = await acl.persistAllowed(ctHandle, userAddress);` and public decryption by `test/asyncDecrypt.ts:125-145 (approx.)` - `const isAllowedForDec = await Promise.all(`.
- **Forge an input proof.** The proof is a coprocessor-signed EIP-712 object binding handles, user, contract and chain (`test/fhevmjsMocked.ts:430-500 (approx.)`).
- **Forge KMS decryption signatures.** `lib/FHE.sol:9330-9500 (approx.)` - `revert InvalidKMSSignatures();`
- **Use `allow`/`allowTransient` on a handle they are not allowed for** - the ACL is specified to revert: `lib/Impl.sol:325-400 (approx.)` - `The caller must be allowed to use handle for allowTransient() to succeed.`
- **Keep transient access after the transaction** - transient storage is cleared at the end of the transaction (`docs/smart_contracts/acl/README.md:28` - `Stored in transient storage, reducing gas costs.`).

### Where the boundary is enforced

- **ACL contract** for `allow`, `allowTransient`, `isAllowed`, `allowForDecryption` - *source not in this working set*.
- **FHEVMExecutor** for operand checks and result grants - *source not in this working set*.
- **InputVerifier** for proof-to-caller binding - *source not in this working set*.
- **KMSVerifier / DecryptionOracle** for public decryption - *source not in this working set*.
- **In this repository**, the only enforced boundary is dApp code calling `FHE.isSenderAllowed` and reverting (e.g. `examples/EncryptedERC20.sol:95-125`), plus the SDK/mock checks in tests.

The docs summarise the intended developer responsibility:

- `docs/smart_contracts/acl/acl_examples.md:115-150 (approx.)` - `Failing to perform this verification can expose the system to inference attacks where malicious actors attempt to deduce private information.`
- `docs/smart_contracts/acl/acl_examples.md:150-171 (approx.)` - `a value that needs to be reencrypted must be explicitly authorized for both the user and the contract.`

---

## What I could not find or read

1. **The ACL contract implementation** (`ACL.sol`) - not in the working set; only `IACL` in `lib/Impl.sol` and an address stub. This is the decisive gap: the actual check that rejects an unauthorized `allow`/`allowTransient`/`allowForDecryption` cannot be cited.
2. **FHEVMExecutor, InputVerifier, KMSVerifier, DecryptionOracle** - only interfaces in `lib/Impl.sol`/`lib/FHE.sol`. The operand-access check and the automatic result grants are therefore inferred from docs and tests, not read.
3. **Exact line numbers** for `lib/FHE.sol` and long docs - the request forbids tools, and the attached text is unnumbered; ranges marked *(approx.)* are best-effort counts. Quotes are verbatim and unique.

No repository change is needed for this mission; it is a trace question, so no patch plan is proposed.