# EOS Reimagined, SplitDeck build

`EOSSDK-Win64-Shipping.dll` in this folder is EOS Reimagined (GPL-3.0, https://github.com/anishgoyal1108/EOS-Reimagined),
a free replacement of the Epic Online Services library that plays over the local network. It is shipped unmodified
in its license (`LICENSE`, GPL-3.0); SplitDeck itself is MIT and only loads it, in place of a game's own
`EOSSDK-Win64-Shipping.dll`, for one session.

## Corresponding source

- Upstream tag `v0.1.0-alpha.2` (commit `82f0af9`), the latest upstream release.
- Plus `splitdeck-fork.patch` (seven commits, `git am` on that tag):
  1. Connect: announce ourselves to peers already on the mesh at login (a player who joined the mesh before
     `EOS_Connect_Login` was never introduced, the host refused its lobby join with `LobbyNotOwner`).
  2. Lobby: admit a join by id to any public lobby. Games find the host's lobby through a search of their own and
     then call `JoinLobbyById` without `bEnableJoinById` (Nomad Drive); the probe and the join request now admit
     it for a `PUBLICADVERTISED` lobby. Invite-only and join-via-presence lobbies still refuse it.
  3. PlayerDataStorage: keep each player's files locally under the data directory. The whole interface and its
     file-transfer handles, over `<data dir>/player-data/<ProductUserId>/` (each player's Wine prefix holds its own
     data directory): query, list, metadata (size, MD5, name, modification time), chunked reads and writes driven
     from `EOS_Platform_Tick` with continue / fail / cancel, writes through a temporary file renamed on completion,
     duplicate, delete; filenames encoded to a portable alphabet, path-like names refused. Nothing goes over the
     network. Upstream answers an empty store instead; its five PlayerDataStorage entries leave the stub
     generator's table of empty answers. (Species: Unknown, Unreal Engine 5: after joining the lobby the guest
     listed its stored files, got `NotImplemented` and never opened P2P to the host.)
  4. Sessions: send and receive session invites over the mesh (`SendInvite`, `SessionInviteReceived`, `QueryInvites`,
     `GetInviteCount`, `GetInviteIdByIndex`, `CopySessionHandleByInviteId`, `RejectInvite`). Redpoint EOS hosts invite
     the lobby member into the game session (Species: Unknown). At most 64 invites are kept.
  5. Connect: name each player's external account by its Epic account id. Upstream answers the external account
     calls with the ProductUserId as the account id; the game, though, holds each friend's key-derived Epic account
     id (from Auth, Friends and UserInfo) and resolves it to a ProductUserId. The copies, `GetProductUserIdMapping`
     and the mapping queries use the Epic account id (the router hands each peer's to Connect when it joins the
     mesh; a peer not proved yet keeps its ProductUserId), and `GetExternalAccountMapping` /
     `QueryExternalAccountMappings` resolve an Epic account id, in either case, to the local ProductUserId or a mesh
     peer's. (Just Die Already, Unreal Engine 4.25: on each new mesh friend the game queried the mapping, read a
     null ProductUserId and crashed with an access violation.)
  6. Friends: `EOSR_MESH_FRIENDS=0` (file key `mesh_friends`) keeps mesh peers off the friends list: no friend, no
     `FriendsUpdate`; lobbies, sessions and P2P are unchanged. On by default, and recorded in `runtime.json`.
  7. Trace: with `EOSR_TRACE=full`, the sink flushes right before each completion or notification callback hands
     control to the game, so a crash inside a callback keeps the lines that led to it. Lighter levels still flush at
     tick boundaries.

Six commits of the earlier `v0.1.0-alpha.1` fork (splitdeck.7) are no longer carried, because `v0.1.0-alpha.2` does
the same: a join by id completes once the host's lobby state has arrived (the join answer carries the full lobby and
the completion waits for the host's acknowledgement), the sanctions query answers an empty list (upstream's table of
empty answers), the host hears a member's own attribute change, a kept lobby details handle follows the live lobby,
a pending P2P connection asks a returning peer again, and a silent peer is no longer dropped after 10 seconds
(upstream keeps it 30 seconds and makes the time configurable; SplitDeck sets `EOSR_PEER_TIMEOUT_SECONDS=60` for each
player, as an Unreal Engine game stops ticking for 13 seconds while it loads a level).

## Build

Cross-compiled with MinGW-w64 on Linux, as upstream documents:

    git clone --branch v0.1.0-alpha.2 https://github.com/anishgoyal1108/EOS-Reimagined.git
    cd EOS-Reimagined && git am /path/to/splitdeck-fork.patch
    cmake -S . -B build-win -G Ninja -DCMAKE_TOOLCHAIN_FILE=cmake/toolchain-mingw-w64.cmake -DBUILD_TESTING=OFF \
          -DEOSR_VERSION=0.1.0-alpha.2-splitdeck.8 -DEOSR_BUILD_REVISION=v0.1.0-alpha.2+splitdeck.8
    cmake --build build-win

SHA-256 of the shipped library: `f24270378f40b400cf0361b1d04a851afdfccc66e32198466b670c0fcc513240`.
The upstream test suite passes on the patched tree, built natively with g++ (29 December 2026): 25 ctest suites run
one after the other, 1028 unit test cases, among them the cases of the seven commits (a join by id to an unflagged
public lobby and its refusal in a join-via-presence one, the local player storage, session invites, an Epic account id
mapped to us or a mesh peer, mesh friends turned off and its configuration, a full trace on disk before a callback
runs). The two-process join and mesh suites share ports and fail when ctest runs them in parallel. A test for the
dropped P2P commit (a connection opened while the peer was off the mesh is requested again when it returns, over two
real routers on loopback) also passes on `v0.1.0-alpha.2` without it.
