# Access control for FHEVM ciphertext handles

Working set is only three files (`examples/EncryptedERC20.sol`, `lib/FHE.sol`, `lib/Impl.sol`), so the on-chain enforcement contract (ACL) and the executor are outside it. I mark what is inference versus what is quoted.

---

## 1. The lifecycle, hop by hop

**H1. A handle is created from an encrypted input.**
- `examples/EncryptedERC20.sol:79` `transfer(to, FHE.fromExternal(encryptedAmount, inputProof));`
- `FHE.fromExternal` is a thin wrapper; the real work is in `Impl.verify`.
- `lib/Impl.sol:670` `result = IFHEVMExecutor($.FHEVMExecutorAddress).verifyCiphertext(inputHandle, msg.sender, inputProof, toType);`
- Note the caller address passed to the verifier is `msg.sender`, i.e. the dApp contract, not the end user (inference: the input proof is bound to the dApp, not to the user).
- `lib/Impl.sol:671` `IACL($.ACLAddress).allowTransient(result, msg.sender);`

**H2. A handle is created by an FHE operation.**
- `examples/EncryptedERC20.sol:211` `euint64 newBalanceTo = FHE.add(balances[to], transferValue);`
- `lib/Impl.sol:440` `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheAdd(lhs, rhs, scalarByte);`
- `examples/EncryptedERC20.sol:194` `ebool allowedTransfer = FHE.le(amount, currentAllowance);`
- `lib/Impl.sol:606` `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheLe(lhs, rhs, scalarByte);`
- `lib/Impl.sol:658` `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheIfThenElse(control, ifTrue, ifFalse);`
- What the executor does with the result's ACL entry is not visible in these files (see §5).

**H3. The dApp persists access for itself and for users.**
- `examples/EncryptedERC20.sol:172-174` `FHE.allowThis(amount);`
- `lib/FHE.sol:9082` `Impl.allow(euint64.unwrap(value), address(this));`
- `lib/Impl.sol:773` `IACL($.ACLAddress).allow(handle, account);`
- `examples/EncryptedERC20.sol:214` `FHE.allow(newBalanceTo, to);`

**H4. Transient access (this transaction only).**
- `lib/FHE.sol:9090` `Impl.allowTransient(euint64.unwrap(value), account);`
- `lib/Impl.sol:763` `IACL($.ACLAddress).allowTransient(handle, account);`

**H5. Public decryption permission.**
- `lib/FHE.sol:9449` `IACL($$.ACLAddress).allowForDecryption(ctsHandles);`
- `lib/Impl.sol:785` `IACL($.ACLAddress).allowForDecryption(handleArray);`

**H6. A user tries to use a handle; the dApp checks.**
- `examples/EncryptedERC20.sol:88` `require(FHE.isSenderAllowed(amount));`
- `lib/FHE.sol:9067` `return Impl.isAllowed(euint64.unwrap(value), msg.sender);`
- `lib/Impl.sol:813` `return IACL($.ACLAddress).isAllowed(handle, account);`
- `lib/Impl.sol:351` `function isAllowed(bytes32 handle, address account) external view returns (bool);`
- Same check at `examples/EncryptedERC20.sol:121` and `examples/EncryptedERC20.sol:158` (`require(FHE.isSenderAllowed(amount));`).

**H7. Unauthorized grants are rejected by the ACL.**
- `lib/Impl.sol:332` `The caller must be allowed to use handle for allow() to succeed. If not, allow() reverts.`
- `lib/Impl.sol:324` `The Coprocessor contract can always allowTransient(), contrarily to allow().`

**H8. Decryption request and callback verification.**
- `lib/FHE.sol:9450` `IDecryptionOracle($.DecryptionOracleAddress).requestDecryption(requestID, ctsHandles, callbackSelector);`
- `lib/FHE.sol:9451` `saveRequestedHandles(requestID, ctsHandles);`
- `lib/FHE.sol:9482` `@notice  Warning: MUST be called directly in the callback function called by the relayer.`
- `lib/FHE.sol:9493` `IKMSVerifier($.KMSVerifierAddress).verifyDecryptionEIP712KMSSignatures(`

---

## 2. Every function that grants access, and the state it writes

Persistent grants:
- `lib/Impl.sol:771-773` `IACL($.ACLAddress).allow(handle, account);` — writes the ACL's persistent permission entry (the ACL's storage is not in this working set).
- `lib/FHE.sol:9073-9076` `Impl.allow(euint64.unwrap(value), account);` — same, for `euint64`; the same wrapper exists for all 11 encrypted types.
- `lib/FHE.sol:9081-9084` `Impl.allow(euint64.unwrap(value), address(this));` — persistent grant to the calling contract (`allowThis`).

Transient grants:
- `lib/Impl.sol:761-763` `IACL($.ACLAddress).allowTransient(handle, account);` — writes ACL transient storage, valid for the transaction.
- `lib/Impl.sol:668-672` `IACL($.ACLAddress).allowTransient(result, msg.sender);` — the input-verification path grants transient access to the dApp.
- `lib/FHE.sol:8834` `Impl.cleanTransientStorageACL();` — clears the transient state (and `Impl.cleanTransientStorageInputVerifier()` on the next line).

Decryption grants:
- `lib/Impl.sol:781-785` `IACL($.ACLAddress).allowForDecryption(handleArray);` — permanently marks the handle public.
- `lib/FHE.sol:9438-9453` `IACL($$.ACLAddress).allowForDecryption(ctsHandles);` plus the oracle call, the `requestedHandles` mapping (`lib/FHE.sol:9477`) and `counterRequest` increment (`lib/FHE.sol:9452`).

Trust-anchor writes (not handle grants, but they decide who is consulted):
- `lib/Impl.sol:415-421` `$.InputVerifierAddress = fhevmConfig.InputVerifierAddress;`
- `lib/Impl.sol:427-430` `$.DecryptionOracleAddress = decryptionOracle;`

dApp-level grants (the example):
- `examples/EncryptedERC20.sol:170-175` writes `allowances[owner][spender]` and grants to this contract, owner and spender.
- `examples/EncryptedERC20.sol:208-220` writes `balances[to]` / `balances[from]` and grants to this contract, `to` and `from`.
- `examples/EncryptedERC20.sol:61-67` writes `balances[owner()]` and grants to this contract and the owner.

No revoke function exists: I read the whole `IACL` interface, whose complete function list is allowTransient, allow, cleanTransientStorage, isAllowed, allowForDecryption, isAllowedForDecryption (`lib/Impl.sol:314-367`). Grants are therefore append-only.

---

## 3. Paths that consume a handle without checking, or widen access

Unchecked reads (design, inference):
- `examples/EncryptedERC20.sol:98-100` `return balances[wallet];` returns any wallet's handle. Safe only because holding a handle is not the same as being allowed to use it.
- `examples/EncryptedERC20.sol:132-134` `return _allowance(owner, spender);` same for allowances.

Unchecked operand use (relies on the executor):
- `examples/EncryptedERC20.sol:196` `ebool canTransfer = FHE.le(amount, balances[owner]);` consumes the owner's balance handle with no local `isAllowed` check.
- `lib/Impl.sol:432-441` `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheAdd(lhs, rhs, scalarByte);` the library forwards handles without checking them.
- Whether the executor rejects unauthorized operands cannot be confirmed from this working set (see §5).

Intentional widening:
- `examples/EncryptedERC20.sol:213-214` `FHE.allowThis(newBalanceTo);` then `FHE.allow(newBalanceTo, to);` gives the recipient permanent access to their new balance; the function documents `@dev Updates balances and sets appropriate permissions` (`examples/EncryptedERC20.sol:203`).
- `examples/EncryptedERC20.sol:173-174` `FHE.allow(amount, owner);` / `FHE.allow(amount, spender);` deliberately gives the spender access to the allowance handle.

Reliance on the ACL (unprovable here):
- `lib/FHE.sol:9449` `IACL($$.ACLAddress).allowForDecryption(ctsHandles);` is called with whatever handles the dApp passes, with no local `isAllowed` check first. If the ACL does not check the caller, this is a decrypt-anything primitive; if it does, it is fine. The ACL source is missing.

Callback weakness (potential bug, inference):
- `lib/FHE.sol:9484-9498` derives the signed payload from raw calldata (`lib/FHE.sol:9489` `calldatacopy(add(decryptedResult, 0x20), start, length) // Copy the relevant part of calldata to decryptedResult memory`) and only checks KMS signatures. Nothing verifies `msg.sender` is the decryption oracle, and nothing marks a requestID as consumed (`requestedHandles` is never deleted; only duplicate saving is rejected at `lib/FHE.sol:9475` `revert HandlesAlreadySavedForRequestID();`). Replay/double-apply is therefore a dApp responsibility, documented only as a warning (`lib/FHE.sol:9482`).

Transient leak across bundled user operations (documented design risk):
- `lib/FHE.sol:8839-8842` `Impl.cleanTransientStorageACL();` exists precisely because transient allowances survive until cleared; the comment at `lib/FHE.sol:8834` explains the Account-Abstraction bundling use case.

Handle metadata leak (design):
- `lib/FHE.sol:9507` `FheType typeCt = FheType(uint8(handlesList[i][30]));` shows the ciphertext type is encoded in the handle itself, so handles are public metadata, not secrets.

Irrevocability (design consequence):
- Grants cannot be withdrawn, as the IACL list shows (`lib/Impl.sol:314-367`). A spender removed from the allowance mapping keeps the ability to decrypt the old allowance handle forever (inference).

---

## 4. What one attacker-controlled call can and cannot do

Can:
- Create their own handles and obtain transient access for the calling contract: `lib/Impl.sol:671` `IACL($.ACLAddress).allowTransient(result, msg.sender);`
- Compute on handles they are already allowed to use, since operations are forwarded unchecked: `lib/Impl.sol:606` `result = IFHEVMExecutor($.FHEVMExecutorAddress).fheLe(lhs, rhs, scalarByte);`
- Re-grant any handle they are allowed on to arbitrary addresses: `lib/Impl.sol:773` `IACL($.ACLAddress).allow(handle, account);` (the beneficiary is unrestricted).
- Probe permissions with the view function: `lib/Impl.sol:813` `return IACL($.ACLAddress).isAllowed(handle, account);`
- Replay another user's encrypted input against the same dApp, because the proof is bound to the dApp (`lib/Impl.sol:670` `verifyCiphertext(inputHandle, msg.sender, inputProof, toType)`). In EncryptedERC20 this is not theft: the value is used as the caller's own amount (`examples/EncryptedERC20.sol:90` `ebool canTransfer = FHE.le(amount, balances[msg.sender]);`).

Cannot (within what these files show):
- Use or decrypt a handle they are not allowed on, provided the ACL and executor enforce: `lib/Impl.sol:332` `The caller must be allowed to use handle for allow() to succeed. If not, allow() reverts.`
- Pass a victim's handle into EncryptedERC20's entry points: `examples/EncryptedERC20.sol:88` `require(FHE.isSenderAllowed(amount));` reverts because the ACL check is on `msg.sender`.
- Take a victim's balance through `transferFrom` without a homomorphic allowance check: `examples/EncryptedERC20.sol:160` `ebool isTransferable = _updateAllowance(from, spender, amount);` and the transfer value is selected to zero when not transferable at `examples/EncryptedERC20.sol:210` `euint64 transferValue = FHE.select(isTransferable, amount, FHE.asEuint64(0));`.

Where the boundary is: in the ACL contract. The dApp `require` (`examples/EncryptedERC20.sol:88`) is a local guard; the authoritative decision is `IACL.isAllowed` (`lib/Impl.sol:813`) and the ACL's revert rules for grants (`lib/Impl.sol:332`). The InputVerifier binds input proofs, and the executor is expected to check operands, but neither is in this working set.

---

## 5. Could not read / could not find

- ACL implementation (`ACL.sol`): not in the working set. It is the actual enforcement point for `isAllowed`, `allow`, `allowTransient` and `allowForDecryption`; without it §3's decryption question and §4's boundary cannot be proven.
- FHEVMExecutor implementation: not in the working set. The operand check and the ACL entry granted to a newly computed handle are not visible in `lib/Impl.sol`, which only declares the interface (`lib/Impl.sol:41` `function fheAdd(bytes32 lhs, bytes32 rhs, bytes1 scalarByte) external returns (bytes32 result);`).
- InputVerifier and KMSVerifier implementations: not in the working set; proof binding and signature verification are only interfaces here.
- `FHEVMConfig.sol` and `FheType.sol`: not in the working set; the addresses configured at `examples/EncryptedERC20.sol:38` `FHE.setCoprocessor(FHEVMConfig.defaultConfig());` cannot be checked.
- DecryptionOracle implementation: not in the working set; who may call the callback is not determinable.
- Within the three supplied files, no code path was found that lets a caller without ACL permission read or re-grant another user's handle. That is a statement about these files only, not about the deployed system.

No change to the code is requested by this mission; the analysis above is the deliverable.