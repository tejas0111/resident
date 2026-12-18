The access-control boundary is the **ACL contract**, not the FHE Solidity library. The library verifies or forwards handles and calls the ACL; the ACL stores persistent and transient permissions; a consumer rejects an unauthorized user either by requiring `isSenderAllowed` or by an ACL-side revert. The ACL implementation itself is not in this working set, so I can trace the interface and call sites, but not the final revert inside `ACL`.

## 1. Access-control lifecycle, in order

1. An encrypted input handle and its proof enter a contract through `FHE.fromExternal`:
   `examples/EncryptedERC20.sol:73-80` `transfer(to, FHE.fromExternal(encryptedAmount, inputProof));`

2. `Impl.verify` calls the executor, binding the verified input to `msg.sender`:
   `lib/Impl.sol:657-661` `result = IFHEVMExecutor($.FHEVMExecutorAddress).verifyCiphertext(inputHandle, msg.sender, inputProof, toType);`

3. `Impl.verify` immediately grants the caller a **transient** ACL allowance on the resulting handle:
   `lib/Impl.sol:657-661` `IACL($.ACLAddress).allowTransient(result, msg.sender);`

4. Computation results are documented as receiving transient allowance for the calling contract automatically:
   `docs/smart_contracts/acl/acl_examples.md:80-89` `Some functions automatically grant transient allowances to the calling contract, simplifying workflow.`

5. A contract persists access with `allowThis` or `allow`; `allowThis` is only shorthand for `allow(..., address(this))`:
   `docs/smart_contracts/acl/README.md:31-33` `TFHE.allowThis(ciphertext)` is shorthand for `TFHE.allow(ciphertext, address(this))`.

6. `Impl.allow` forwards the persistent grant to the ACL:
   `lib/Impl.sol:765-768` `IACL($.ACLAddress).allow(handle, account);`

7. A later access check goes through `Impl.isAllowed` to the ACL:
   `lib/Impl.sol:808-811` `return IACL($.ACLAddress).isAllowed(handle, account);`

8. The concrete reject in the attached application code is an ordinary Solidity `require`:
   `examples/EncryptedERC20.sol:86-92` `require(FHE.isSenderAllowed(amount));`

9. ACL-side grants are supposed to revert if the caller is not already allowed:
   `lib/Impl.sol:321-336` `If not, allow() reverts.`

10. Public decryption deliberately widens access to everyone who can read the handle:
    `lib/Impl.sol:776-781` `IACL($.ACLAddress).allowForDecryption(handleArray);`

11. Reencryption requires explicit access for both the user and the contract:
    `docs/smart_contracts/acl/acl_examples.md:139-143` `a value that needs to be reencrypted must be explicitly authorized for both the user and the contract.`

## 2. Functions that grant access and the state they write

### Persistent access

- `FHE.allow(value, account)` → `Impl.allow` → `IACL.allow`: writes a persistent ACL entry for `(handle, account)`.
  `lib/Impl.sol:765-768` `IACL($.ACLAddress).allow(handle, account);`

- The persistent entry lives in dedicated ACL contract storage:
  `docs/smart_contracts/acl/README.md:21-24` `Stored in a dedicated contract for persistent storage.`

- `FHE.allowThis(value)` is not a separate ACL primitive. It writes the same persistent entry with `account = address(this)`:
  `docs/smart_contracts/acl/README.md:31-33` `TFHE.allowThis(ciphertext)` is shorthand for `TFHE.allow(ciphertext, address(this))`.

### Transient access

- `FHE.allowTransient(value, account)` → `Impl.allowTransient` → `IACL.allowTransient`: writes a transient entry valid for the current transaction.
  `lib/Impl.sol:754-757` `IACL($.ACLAddress).allowTransient(handle, account);`

- Transient entries are stored in transient storage rather than persistent ACL storage:
  `docs/smart_contracts/acl/README.md:25-29` `Stored in transient storage, reducing gas costs.`

- `Impl.verify` writes a transient entry for the verified input handle to the caller:
  `lib/Impl.sol:657-661` `IACL($.ACLAddress).allowTransient(result, msg.sender);`

### Automatic transient grants

- `FHE.asEuintXX`, `FHE.asEbool`, `FHE.asEaddress`, `FHE.randXX`, `FHE.add`, and `FHE.select` are documented as automatically granting transient allowance to the calling contract:
  `docs/smart_contracts/acl/acl_examples.md:80-89` `Some functions automatically grant transient allowances to the calling contract, simplifying workflow.`

### Public-decryption access

- `FHE.makePubliclyDecryptable(value)` → `Impl.makePubliclyDecryptable` → `IACL.allowForDecryption`: marks the handle publicly decryptable.
  `lib/Impl.sol:776-781` `IACL($.ACLAddress).allowForDecryption(handleArray);`

- `FHE.requestDecryption(...)` also reaches `allowForDecryption` and records request handles, but its generated wrapper is in `codegen/templates.ts`; I could not pin an exact line for it in this pack, so I am not inventing one.

### Cleanup, not a grant

- `Impl.cleanTransientStorageACL` clears transient ACL entries:
  `lib/Impl.sol:787-790` `IACL($.ACLAddress).cleanTransientStorage();`

- `Impl.cleanTransientStorageInputVerifier` clears transient input proofs:
  `lib/Impl.sol:796-799` `IInputVerifier($.InputVerifierAddress).cleanTransientStorage();`

## 3. Paths that consume without checking, or that widen access

- `isAllowed` is only a view. It returns a boolean and does not revert.
  `lib/Impl.sol:808-811` `return IACL($.ACLAddress).isAllowed(handle, account);`
  **Inference:** a contract that calls `isAllowed` but ignores the result has no enforcement.

- The documentation explicitly warns that failing to check the sender enables an inference attack:
  `docs/smart_contracts/acl/acl_examples.md:107-122` `To prevent this, always use the `TFHE.isSenderAllowed()` function to verify that the sender has legitimate access to the encrypted amount being transferred.`
  This is a documented application-level risk, not an ACL bug.

- `balanceOf` returns a handle to any caller without an ACL check:
  `examples/EncryptedERC20.sol:94-99` `return balances[wallet];`
  **Inference:** this is a design choice, not a plaintext leak: a handle is an opaque reference, and decryption still requires ACL permission.

- `allow` can widen access to any address chosen by the caller:
  `lib/Impl.sol:765-768` `IACL($.ACLAddress).allow(handle, account);`
  This is documented ACL design: the ACL is an explicit permission manager. It becomes an application bug if a contract passes an attacker-controlled `account` for a sensitive handle.

- `allowTransient` has the same shape, but only for the transaction:
  `lib/Impl.sol:754-757` `IACL($.ACLAddress).allowTransient(handle, account);`

- The Coprocessor is documented as always able to call `allowTransient`, unlike `allow`:
  `lib/Impl.sol:315-330` `The Coprocessor contract can always allowTransient(), contrarily to allow().`
  This is a documented privileged boundary, not an unintended widening.

- `allowForDecryption` intentionally makes the handle public:
  `lib/Impl.sol:776-781` `IACL($.ACLAddress).allowForDecryption(handleArray);`
  This is design. Calling it on a secret handle would be an application error.

- `_approve` intentionally grants the spender access to the allowance handle:
  `examples/EncryptedERC20.sol:169-174` `FHE.allow(amount, spender);`
  This is ordinary ERC20 allowance logic.

- `_transfer` intentionally grants the recipient access to their new balance handle:
  `examples/EncryptedERC20.sol:207-219` `FHE.allow(newBalanceTo, to);`
  This is intended token behavior.

- I found no other path in the attached Solidity that consumes a handle for a protected ACL operation without involving the ACL. I looked at `lib/Impl.sol`, `examples/EncryptedERC20.sol`, and the attached ACL documentation. I could not check `ACL.sol`, `FHEVMExecutor.sol`, or `InputVerifier.sol`, because they are not in this working set.

## 4. What one attacker-controlled contract call can and cannot do

**Can:**

- Create handles from its own encrypted inputs and receive transient access to them:
  `lib/Impl.sol:657-661` `IACL($.ACLAddress).allowTransient(result, msg.sender);`

- Use transient access during that transaction, and persist or delegate access only through the ACL grant functions:
  `lib/Impl.sol:754-757` `IACL($.ACLAddress).allowTransient(handle, account);`

- Read handles exposed by public view functions:
  `examples/EncryptedERC20.sol:94-99` `return balances[wallet];`

- Publicly decrypt a handle only after someone with access marks it publicly decryptable:
  `lib/Impl.sol:776-781` `IACL($.ACLAddress).allowForDecryption(handleArray);`

**Cannot:**

- Use another user's handle in an ACL-protected operation without an ACL entry. The grant functions are documented to revert when the caller is not already allowed:
  `lib/Impl.sol:321-336` `If not, allow() reverts.`

- Reencrypt another user's handle without explicit access for both the user and the contract:
  `docs/smart_contracts/acl/acl_examples.md:139-143` `a value that needs to be reencrypted must be explicitly authorized for both the user and the contract.`

- Keep transient access after the transaction ends:
  `docs/smart_contracts/acl/README.md:25-29` `Stored in transient storage, reducing gas costs.`

The boundary is enforced at the `IACL` calls made by `Impl` and, for application logic, at explicit checks such as:
`examples/EncryptedERC20.sol:86-92` `require(FHE.isSenderAllowed(amount));`

**Inference:** if a victim contract itself exposes a function that grants an attacker-chosen address access, the attacker can widen access through that contract. That would be an application-level authorization bug, not a failure of the ACL primitive.

## Could not read or could not find

- `ACL.sol`, `FHEVMExecutor.sol`, `InputVerifier.sol`, the Gateway/KMS contracts, and the generated `lib/FHE.sol` are not in the attached working set. Only interfaces, docs, and wrappers are present. This matters because the exact revert that rejects an unauthorized user lives inside the ACL implementation, not in the attached library.
- I could not pin an exact line in `codegen/templates.ts` for the generated `FHE.requestDecryption` wrapper.
- I found no concrete access-control bug in the attached lines. I cannot clear the unattached ACL implementation, and 33 files were omitted from the pack by the token limit.