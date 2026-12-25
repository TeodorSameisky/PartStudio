-- A database of the first version of PartStudio with invented data in every state.
-- Written by its own code before it was replaced. Only columns and rows, without rules.

CREATE TABLE account_emailaddress ("id" integer, "email" character varying(254), "verified" boolean, "primary" boolean, "user_id" uuid);
INSERT INTO account_emailaddress VALUES
(1, 'ada@example.com', true, true, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(2, 'ben@example.com', true, true, 'be367adfafed4105bd9fcc0f8eee1688'::uuid),
(3, 'cora@example.com', true, true, '92f904f87a6046e1a0489e72a9053883'::uuid),
(4, 'dan@example.com', true, true, '291adf54e83f4e2eacd496570403ec45'::uuid);

CREATE TABLE accounts_groupmapping ("id" uuid, "group" character varying(200), "role_id" uuid);
INSERT INTO accounts_groupmapping VALUES
('dab5092137df44159dee0ffb9f6a6b70'::uuid, 'buyers', 'f6fef8ab98f64770b0908cb96ee9e969'::uuid);

CREATE TABLE accounts_role ("id" uuid, "name" character varying(100), "description" character varying(300));
INSERT INTO accounts_role VALUES
('2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid, 'Engineer', 'Prepares parts and CAD data for approval.'),
('55fbdc344f8c4ec7b8c6ee9bd529657c'::uuid, 'Viewer', 'Looks up parts.'),
('942a16602e3042039d686f3b1fa268bf'::uuid, 'Librarian', 'Maintains the library and runs imports.'),
('bb7e6459eef34115897002666e5f81b2'::uuid, 'Approver', 'Approves parts, CAD data and manufacturers.'),
('ccca8beb5f8445209f037503e56aeefa'::uuid, 'Administrator', 'Manages users, roles, numbering and the audit log.'),
('f6fef8ab98f64770b0908cb96ee9e969'::uuid, 'Buyer', 'Enters prices');

CREATE TABLE accounts_roleprivilege ("id" bigint, "privilege" character varying(50), "role_id" uuid);
INSERT INTO accounts_roleprivilege VALUES
(1, 'part.view', '55fbdc344f8c4ec7b8c6ee9bd529657c'::uuid),
(2, 'cad.view', '55fbdc344f8c4ec7b8c6ee9bd529657c'::uuid),
(3, 'parity.view', '55fbdc344f8c4ec7b8c6ee9bd529657c'::uuid),
(4, 'part.view', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(5, 'cad.view', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(6, 'parity.view', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(7, 'cad.download', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(8, 'part.draft', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(9, 'part.submit', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(10, 'cad.draft', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(11, 'source.draft', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(12, 'part.view', '942a16602e3042039d686f3b1fa268bf'::uuid),
(13, 'cad.view', '942a16602e3042039d686f3b1fa268bf'::uuid),
(14, 'parity.view', '942a16602e3042039d686f3b1fa268bf'::uuid),
(15, 'cad.download', '942a16602e3042039d686f3b1fa268bf'::uuid),
(16, 'part.draft', '942a16602e3042039d686f3b1fa268bf'::uuid),
(17, 'part.submit', '942a16602e3042039d686f3b1fa268bf'::uuid),
(18, 'cad.draft', '942a16602e3042039d686f3b1fa268bf'::uuid),
(19, 'source.draft', '942a16602e3042039d686f3b1fa268bf'::uuid),
(20, 'parity.verify', '942a16602e3042039d686f3b1fa268bf'::uuid),
(21, 'import.run', '942a16602e3042039d686f3b1fa268bf'::uuid),
(22, 'export.run', '942a16602e3042039d686f3b1fa268bf'::uuid),
(23, 'category.manage', '942a16602e3042039d686f3b1fa268bf'::uuid),
(24, 'part.view', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(25, 'cad.view', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(26, 'parity.view', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(27, 'cad.download', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(28, 'part.approve', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(29, 'cad.approve', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(30, 'source.approve', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(31, 'parity.verify', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(32, 'part.view', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(33, 'cad.view', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(34, 'parity.view', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(35, 'user.manage', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(36, 'audit.view', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(37, 'kpn.manage', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(38, 'category.manage', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(39, 'price.manage', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(40, 'product.view', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(41, 'product.view', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(42, 'product.download', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(43, 'product.release', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(44, 'product.view', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(45, 'product.download', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(46, 'product.edit', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(47, 'product.view', '942a16602e3042039d686f3b1fa268bf'::uuid),
(48, 'product.download', '942a16602e3042039d686f3b1fa268bf'::uuid),
(49, 'product.edit', '942a16602e3042039d686f3b1fa268bf'::uuid),
(50, 'product.view', '55fbdc344f8c4ec7b8c6ee9bd529657c'::uuid),
(51, 'cost.view', 'ccca8beb5f8445209f037503e56aeefa'::uuid),
(52, 'cost.view', 'bb7e6459eef34115897002666e5f81b2'::uuid),
(53, 'cost.view', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(54, 'cost.edit', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid),
(55, 'cost.view', '942a16602e3042039d686f3b1fa268bf'::uuid),
(56, 'cost.edit', '942a16602e3042039d686f3b1fa268bf'::uuid),
(57, 'cost.edit', 'f6fef8ab98f64770b0908cb96ee9e969'::uuid),
(58, 'cost.view', 'f6fef8ab98f64770b0908cb96ee9e969'::uuid),
(59, 'part.view', 'f6fef8ab98f64770b0908cb96ee9e969'::uuid),
(60, 'product.view', 'f6fef8ab98f64770b0908cb96ee9e969'::uuid);

CREATE TABLE accounts_user ("password" character varying(128), "last_login" timestamp with time zone, "is_superuser" boolean, "username" character varying(150), "first_name" character varying(150), "last_name" character varying(150), "email" character varying(254), "is_staff" boolean, "is_active" boolean, "date_joined" timestamp with time zone, "id" uuid, "avatar_key" character varying(16));
INSERT INTO accounts_user VALUES
('!J8YmzPWEnudrr90qZSdzWrywUksJEzri8iOkw2e5', NULL, false, 'dan', 'Dan', 'Left', 'dan@example.com', false, false, '2026-12-24 22:59:19.203229+00:00'::timestamptz, '291adf54e83f4e2eacd496570403ec45'::uuid, ''),
('!USLzadKaz3znws8gdlmoeFE4Binz2MhQFr5S37Jy', NULL, false, 'ada', 'Ada', 'Example', 'ada@example.com', false, true, '2026-12-24 22:59:19.175052+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '733d14d5b154ec56'),
('!kwXD5BJmS2vFjb876E5InbVmsRbEcYsNhdXkuI6Y', NULL, false, 'cora', '', '', 'cora@example.com', false, true, '2026-12-24 22:59:19.197026+00:00'::timestamptz, '92f904f87a6046e1a0489e72a9053883'::uuid, ''),
('!m8H61SEgVaj5A7nO7LADhFTqz8SFdHwy3yj6IqMd', NULL, false, 'ben', 'Ben', 'Example', 'ben@example.com', false, true, '2026-12-24 22:59:19.189481+00:00'::timestamptz, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('md5$3GkMhcxJVXM1dmWvQ0kFgB$c3dbb353f10838c1dae22faab5af367a', NULL, true, 'rescue', '', '', '', true, true, '2026-12-24 22:59:17.067670+00:00'::timestamptz, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, '');

CREATE TABLE accounts_useravatar ("user_id" uuid, "content" bytea);
INSERT INTO accounts_useravatar VALUES
('16270cbadf914c459266e4b9ca4f4b80'::uuid, '\x52494646c20000005745425056503820b60000007011009d012a000100013e5128924723a2a1a1202800700a09696ee176b11edc07e00000159bb5e2e4e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db271fc000feff7e5dffffe6095f906ed43ffffd0a1fd0a1fd0a1ffd04800000000000000000'::bytea);

CREATE TABLE accounts_userrole ("id" bigint, "source" character varying(10), "role_id" uuid, "user_id" uuid);
INSERT INTO accounts_userrole VALUES
(1, 'manual', '2dd084b16cdd4ff2adf12f6e0d89cf8c'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(2, 'manual', '942a16602e3042039d686f3b1fa268bf'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(3, 'manual', 'bb7e6459eef34115897002666e5f81b2'::uuid, 'be367adfafed4105bd9fcc0f8eee1688'::uuid),
(4, 'manual', '55fbdc344f8c4ec7b8c6ee9bd529657c'::uuid, '92f904f87a6046e1a0489e72a9053883'::uuid),
(5, 'group', 'f6fef8ab98f64770b0908cb96ee9e969'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid);

CREATE TABLE audit_auditevent ("id" uuid, "at" timestamp with time zone, "actor_label" character varying(200), "action" character varying(100), "entity_type" character varying(100), "entity_id" character varying(100), "entity_label" character varying(300), "before" jsonb, "after" jsonb, "actor_id" uuid, "reason" text);
INSERT INTO audit_auditevent VALUES
('1e625068c2bb4b9db3835fe496487a69'::uuid, '2026-12-24 22:59:19.218658+00:00'::timestamptz, 'rescue', 'role.created', 'accounts.role', 'f6fef8ab-98f6-4770-b090-8cb96ee9e969', 'Buyer', NULL, '{"name": "Buyer", "privileges": ["cost.edit", "cost.view", "part.view", "product.view"], "description": "Enters prices"}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('b45dea3209b5428bb3d9042bdc9416c6'::uuid, '2026-12-24 22:59:19.229622+00:00'::timestamptz, 'rescue', 'group_mapping.created', 'accounts.groupmapping', 'dab50921-37df-4415-9dee-0ffb9f6a6b70', 'buyers → Buyer', NULL, '{"role": "Buyer", "group": "buyers"}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('0578893f3745442dbc6a5541f08a59d3'::uuid, '2026-12-24 22:59:19.279240+00:00'::timestamptz, 'Ada Example', 'user.avatar_set', 'accounts.user', '16270cba-df91-4c45-9266-e4b9ca4f4b80', 'Ada Example', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('ceaac50d7a994d2384516380f008f62c'::uuid, '2026-12-24 22:59:19.285132+00:00'::timestamptz, 'rescue', 'connection.policy_changed', 'connections.allowedprivilege', '1', 'Rules for AI clients', '{"allowed": ["part.view", "product.view"]}'::jsonb, '{"allowed": ["cost.view", "part.view", "product.view"]}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('649c302ed0cc483ea6bbc521123f2d19'::uuid, '2026-12-24 22:59:19.293613+00:00'::timestamptz, 'rescue', 'category.created', 'parts.category', '1a3abbf1-93b9-4b3c-bc09-61b61548b111', '1102 Resistors', NULL, '{"name": "Resistors", "active": true, "description": "Fixed resistors"}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('d63cb0d2389d436593dc76641a7e91d4'::uuid, '2026-12-24 22:59:19.301937+00:00'::timestamptz, 'rescue', 'category.created', 'parts.category', '23f19ec7-00ce-4a29-b9fa-4272da3a2d0d', '1301 Connectors', NULL, '{"name": "Connectors", "active": true, "description": ""}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('e396ddab64be42d6a42a2215cd462402'::uuid, '2026-12-24 22:59:19.315074+00:00'::timestamptz, 'rescue', 'parameter.created', 'parts.parameter', '50548abc-9aec-4c38-8637-6a3db4a86b6a', '1102 Resistance', NULL,  E'{"kind": "Number", "name": "Resistance", "unit": "\\u03a9", "in_use": true, "choices": [], "position": 1, "required": true}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('f2c65c573f2b419a9f49e25f6ccc9c92'::uuid, '2026-12-24 22:59:19.326139+00:00'::timestamptz, 'rescue', 'parameter.created', 'parts.parameter', 'd228089e-d595-4b9d-a6eb-2e168180f8c1', '1102 Package', NULL, '{"kind": "Choice from a list", "name": "Package", "unit": "", "in_use": true, "choices": ["0402", "0603"], "position": 2, "required": false}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('bd340575bb914f70bd43624a642c9ec4'::uuid, '2026-12-24 22:59:19.340950+00:00'::timestamptz, 'rescue', 'numbers.reserved', 'parts.numberreservation', '83717994-f653-4b9b-b862-52393f28559b', '1102-100 to 1102-120', NULL, NULL, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, 'Old library'),
('d9d31acd3a754fa887ef82331de3302b'::uuid, '2026-12-24 22:59:19.353269+00:00'::timestamptz, 'rescue', 'numbers.reserved', 'parts.numberreservation', '2fd32944-8127-43b4-a08b-424b3b6c0eea', '1301-001 to 1301-003', NULL, NULL, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, 'Sketches'),
('5d8b82162b524684a63acf01aea2ab85'::uuid, '2026-12-24 22:59:19.358214+00:00'::timestamptz, 'rescue', 'numbers.closed', 'parts.numberreservation', '2fd32944-8127-43b4-a08b-424b3b6c0eea', '1301-001 to 1301-003', NULL, NULL, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('995a2c72474d442aa7246f4c5fe5a4f5'::uuid, '2026-12-24 22:59:19.375527+00:00'::timestamptz, 'Ada Example', 'manufacturer.created', 'sources.manufacturer', 'fdbbe46e-9fa0-4f4e-8f77-b8cefab3c296', 'Vishay', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d67689c8bb5941e6a288c569e82d0185'::uuid, '2026-12-24 22:59:19.405083+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', 'eb9dfbad-e7b6-4664-aae0-f878bcc53747', 'Vishay CRCW0603-10K', NULL, '{"mpn": "CRCW0603-10K", "rohs": "Compliant", "notes": "", "custom_made": "No", "description": "Chip resistor", "manufacturer": "Vishay", "datasheet_url": "https://example.com/crcw.pdf"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('c7b4475f56e8401c9605f16e4d1920da'::uuid, '2026-12-24 22:59:19.412910+00:00'::timestamptz, 'Ada Example', 'mpn.submitted', 'sources.manufacturerpart', 'eb9dfbad-e7b6-4664-aae0-f878bcc53747', 'Vishay CRCW0603-10K', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('1237206c5468490283fbc274cb03683b'::uuid, '2026-12-24 22:59:19.424154+00:00'::timestamptz, 'Ben Example', 'mpn.approved', 'sources.manufacturerpart', 'eb9dfbad-e7b6-4664-aae0-f878bcc53747', 'Vishay CRCW0603-10K', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('201e52e75e3d4feb8832c854f998b479'::uuid, '2026-12-24 22:59:19.441126+00:00'::timestamptz, 'Ada Example', 'mpn.status', 'sources.manufacturerpart', 'eb9dfbad-e7b6-4664-aae0-f878bcc53747', 'Vishay CRCW0603-10K', '{"status": "Unknown", "last_buy_date": ""}'::jsonb, '{"status": "Active", "last_buy_date": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'https://example.com/status'),
('fb199f752b004cb481a89c3ba0b4592d'::uuid, '2026-12-24 22:59:19.457619+00:00'::timestamptz, 'Ada Example', 'manufacturer.created', 'sources.manufacturer', '30ff366a-20fb-46d1-b598-ba26c2bfe85d', 'Yageo', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('5a870f8fcca44c46b1c63e4518064605'::uuid, '2026-12-24 22:59:19.463711+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', '8a6ae6d8-32b1-427d-be72-e58d69ecd125', 'Yageo RC0603-10K', NULL, '{"mpn": "RC0603-10K", "rohs": "Unknown", "notes": "", "custom_made": "No", "description": "Chip resistor", "manufacturer": "Yageo", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('04725cf4457a4ef0a66d40c6d9093f24'::uuid, '2026-12-24 22:59:19.470529+00:00'::timestamptz, 'Ada Example', 'mpn.submitted', 'sources.manufacturerpart', '8a6ae6d8-32b1-427d-be72-e58d69ecd125', 'Yageo RC0603-10K', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('3175ed10dc3f4ed599884fab4d42c02b'::uuid, '2026-12-24 22:59:19.477972+00:00'::timestamptz, 'Ben Example', 'mpn.approved', 'sources.manufacturerpart', '8a6ae6d8-32b1-427d-be72-e58d69ecd125', 'Yageo RC0603-10K', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('8d41d97a24d54af1b84fde19426b8367'::uuid, '2026-12-24 22:59:19.490520+00:00'::timestamptz, 'Ada Example', 'mpn.status', 'sources.manufacturerpart', '8a6ae6d8-32b1-427d-be72-e58d69ecd125', 'Yageo RC0603-10K', '{"status": "Unknown", "last_buy_date": ""}'::jsonb, '{"status": "Last time buy", "last_buy_date": "2027-06-30"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'PCN 2026-14'),
('8832f5ba8b8d40f18e47356ce0953b90'::uuid, '2026-12-24 22:59:19.502767+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', 'c28512eb-7599-4f04-bacd-c672ddc4cf1a', 'Vishay CRCW0603-4K7', NULL, '{"mpn": "CRCW0603-4K7", "rohs": "Unknown", "notes": "", "custom_made": "No", "description": "", "manufacturer": "Vishay", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('e4fd8abefaab4b10afad5fe014d93604'::uuid, '2026-12-24 22:59:19.510350+00:00'::timestamptz, 'Ada Example', 'mpn.submitted', 'sources.manufacturerpart', 'c28512eb-7599-4f04-bacd-c672ddc4cf1a', 'Vishay CRCW0603-4K7', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('1c3de32e1b4c473db70513c703244826'::uuid, '2026-12-24 22:59:19.519962+00:00'::timestamptz, 'Ben Example', 'mpn.approved', 'sources.manufacturerpart', 'c28512eb-7599-4f04-bacd-c672ddc4cf1a', 'Vishay CRCW0603-4K7', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('17ffb92bb29548948e203287a9728b9d'::uuid, '2026-12-24 22:59:19.537459+00:00'::timestamptz, 'Ada Example', 'manufacturer.created', 'sources.manufacturer', 'c9a61d88-8d01-4f8f-a9ac-bb6481e7340a', 'Example Magnetics', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('ca85fd35d4ee493b817ab9bc6cc2cd66'::uuid, '2026-12-24 22:59:19.545730+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', '5b05ee69-051f-4a89-ae0f-f4c2b71ca4e2', 'Example Magnetics T-100', NULL, '{"mpn": "T-100", "rohs": "Unknown", "notes": "Drawing 4711", "custom_made": "Yes", "description": "", "manufacturer": "Example Magnetics", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('596836519ba24a61aa684550fb4e18b0'::uuid, '2026-12-24 22:59:19.552341+00:00'::timestamptz, 'Ada Example', 'mpn.submitted', 'sources.manufacturerpart', '5b05ee69-051f-4a89-ae0f-f4c2b71ca4e2', 'Example Magnetics T-100', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('5aa15946442640b9bb2106688cfd01fa'::uuid, '2026-12-24 22:59:19.560624+00:00'::timestamptz, 'Ben Example', 'mpn.approved', 'sources.manufacturerpart', '5b05ee69-051f-4a89-ae0f-f4c2b71ca4e2', 'Example Magnetics T-100', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('221deb7033924fd7ab49a1bd47fccb94'::uuid, '2026-12-24 22:59:19.577297+00:00'::timestamptz, 'Ada Example', 'manufacturer.created', 'sources.manufacturer', '9b721b67-d9c8-4907-bc86-94f2f94f9857', 'Panasonic', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('5919c016fafa4063b8313cad9d9b98ea'::uuid, '2026-12-24 22:59:19.585334+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', 'd7a3893b-df97-4f8e-866b-78ffdd15c78a', 'Panasonic ERJ-3EKF1002V', NULL, '{"mpn": "ERJ-3EKF1002V", "rohs": "Unknown", "notes": "", "custom_made": "No", "description": "", "manufacturer": "Panasonic", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('a03b08e1b4aa4355b8ddf767b50ad488'::uuid, '2026-12-24 22:59:19.597312+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', 'b3f1544a-7c2c-4151-89be-c23b412516d6', 'Panasonic ERJ-3EKF4701V', NULL, '{"mpn": "ERJ-3EKF4701V", "rohs": "Unknown", "notes": "", "custom_made": "No", "description": "", "manufacturer": "Panasonic", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('c1e7057f4bdb49a3a6bd919a38805bb5'::uuid, '2026-12-24 22:59:19.604090+00:00'::timestamptz, 'Ada Example', 'mpn.submitted', 'sources.manufacturerpart', 'b3f1544a-7c2c-4151-89be-c23b412516d6', 'Panasonic ERJ-3EKF4701V', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('ef306aff4cb945fabeadd332f0387b4b'::uuid, '2026-12-24 22:59:19.618769+00:00'::timestamptz, 'Ada Example', 'review.assigned', 'sources.manufacturerpart', 'b3f1544a-7c2c-4151-89be-c23b412516d6', 'Panasonic ERJ-3EKF4701V', NULL, '{"reviewer": "Ben Example"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('522d43b72ca54c1192ee18864d7bd8c3'::uuid, '2026-12-24 22:59:19.653179+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', '31e264bd-a8eb-4098-800f-53648600e6d8', 'Panasonic ERJ-WRONG', NULL, '{"mpn": "ERJ-WRONG", "rohs": "Unknown", "notes": "", "custom_made": "No", "description": "", "manufacturer": "Panasonic", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d99f34631b5c4d4fb4369c80b4246403'::uuid, '2026-12-24 22:59:19.663780+00:00'::timestamptz, 'Ada Example', 'mpn.discarded', 'sources.manufacturerpart', '31e264bd-a8eb-4098-800f-53648600e6d8', 'Panasonic ERJ-WRONG', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Typing error'),
('8595dd88c2254c5d8563d67852bab7fc'::uuid, '2026-12-24 22:59:19.674671+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', '6a2944c3-eae7-4128-ae4d-5dc9a6d53cff', 'Panasonic ERJ-BACK', NULL, '{"mpn": "ERJ-BACK", "rohs": "Unknown", "notes": "", "custom_made": "No", "description": "", "manufacturer": "Panasonic", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('eed50245d54c4bfa9512539be0939513'::uuid, '2026-12-24 22:59:19.684764+00:00'::timestamptz, 'Ada Example', 'mpn.discarded', 'sources.manufacturerpart', '6a2944c3-eae7-4128-ae4d-5dc9a6d53cff', 'Panasonic ERJ-BACK', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Not needed'),
('e5080453b5604ba4af5537bcd9e69fdf'::uuid, '2026-12-24 22:59:19.692145+00:00'::timestamptz, 'Ada Example', 'mpn.restored', 'sources.manufacturerpart', '6a2944c3-eae7-4128-ae4d-5dc9a6d53cff', 'Panasonic ERJ-BACK', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('4b4a0276b3044be1a145aade21f5b2ab'::uuid, '2026-12-24 22:59:19.705033+00:00'::timestamptz, 'Ada Example', 'mpn.created', 'sources.manufacturerpart', '10a32cb4-aa70-46a4-8776-07803b2069d9', 'Panasonic ERJ-RETURNED', NULL, '{"mpn": "ERJ-RETURNED", "rohs": "Unknown", "notes": "", "custom_made": "No", "description": "", "manufacturer": "Panasonic", "datasheet_url": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('7600f16d70f14798b11d14a5f2b79b65'::uuid, '2026-12-24 22:59:19.710733+00:00'::timestamptz, 'Ada Example', 'mpn.submitted', 'sources.manufacturerpart', '10a32cb4-aa70-46a4-8776-07803b2069d9', 'Panasonic ERJ-RETURNED', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('1ad7afe8fdfb4f599dbb994c995b91ec'::uuid, '2026-12-24 22:59:19.717762+00:00'::timestamptz, 'Ben Example', 'mpn.returned', 'sources.manufacturerpart', '10a32cb4-aa70-46a4-8776-07803b2069d9', 'Panasonic ERJ-RETURNED', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'The datasheet is missing.'),
('bd501a0760b24bb494f3f0a8f5a55eeb'::uuid, '2026-12-24 22:59:19.736279+00:00'::timestamptz, 'Ada Example', 'manufacturer.changed', 'sources.manufacturer', 'fdbbe46e-9fa0-4f4e-8f77-b8cefab3c296', 'Vishay', '{"name": "Vishay", "names": ["Vishay"]}'::jsonb, '{"name": "Vishay", "names": ["Vishay", "Vishay Dale"]}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Used by a distributor'),
('e7b30e944b55482293011356dd169702'::uuid, '2026-12-24 22:59:19.775173+00:00'::timestamptz, 'Ada Example', 'part.created', 'parts.part', '7e3feb90-1a5e-49b5-88d9-eb94df049ac9', '1102-001', NULL,  E'{"notes": "", "origin": "Numbered by PartStudio", "Package": "0603", "revision": 1, "Resistance": "10 k\\u03a9", "description": "Resistor 10k"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('1bfef754cea64c0c8997f2637448bd7f'::uuid, '2026-12-24 22:59:19.793954+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', 'adc7e3c2-cd46-410e-a3e3-c498b988553c', 'Vishay CRCW0603-10K for 1102-001', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Standard part'),
('447ceb6bb9f24aa79f92cbb50fa9769a'::uuid, '2026-12-24 22:59:19.809719+00:00'::timestamptz, 'Ada Example', 'revision.submitted', 'parts.partrevision', '995143e7-a96e-4404-94e9-d12ba1af8371', '1102-001 revision 1', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('267a2c959c734e9fa57b1cebeb2d64c5'::uuid, '2026-12-24 22:59:19.829765+00:00'::timestamptz, 'Ben Example', 'revision.approved', 'parts.partrevision', '995143e7-a96e-4404-94e9-d12ba1af8371', '1102-001 revision 1', NULL,  E'{"notes": "", "Package": "0603", "revision": 1, "Resistance": "10 k\\u03a9", "description": "Resistor 10k"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Looks good'),
('5796721e3d5245d6b5c8439c50657963'::uuid, '2026-12-24 22:59:19.847990+00:00'::timestamptz, 'Ben Example', 'source.approved', 'sources.approvedsource', 'adc7e3c2-cd46-410e-a3e3-c498b988553c', 'Vishay CRCW0603-10K for 1102-001', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Together with revision 1'),
('26ed713b626241318eda86f1558bc154'::uuid, '2026-12-24 22:59:19.870481+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', 'c742d72b-6667-4c24-8c3e-2c599411d35f', 'Yageo RC0603-10K for 1102-001', NULL, '{"restriction": "Only for prototypes"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('1dca10b56f1344b6b22be558a1479425'::uuid, '2026-12-24 22:59:19.892649+00:00'::timestamptz, 'Ben Example', 'source.approved', 'sources.approvedsource', 'c742d72b-6667-4c24-8c3e-2c599411d35f', 'Yageo RC0603-10K for 1102-001', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Second source'),
('02d67431907e4d16b4ae482b8d9f2499'::uuid, '2026-12-24 22:59:19.913030+00:00'::timestamptz, 'Ada Example', 'revision.started', 'parts.partrevision', 'e921fee3-ffd1-4db1-a140-80bdba47b638', '1102-001 revision 2', NULL,  E'{"notes": "", "Package": "0603", "revision": 2, "Resistance": "10 k\\u03a9", "description": "Resistor 10k"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Tolerance was missing'),
('3878f965c6384f0c9d6477fb124027fb'::uuid, '2026-12-24 22:59:19.941207+00:00'::timestamptz, 'Ada Example', 'revision.edited', 'parts.partrevision', 'e921fee3-ffd1-4db1-a140-80bdba47b638', '1102-001 revision 2',  E'{"notes": "", "Package": "0603", "revision": 2, "Resistance": "10 k\\u03a9", "description": "Resistor 10k"}'::jsonb,  E'{"notes": "Rated at 70 \\u00b0C", "Package": "0603", "revision": 2, "Resistance": "10 k\\u03a9", "description": "Resistor 10k 1%"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Tolerance was missing'),
('395a259e4c9245d7a2942e1bd05e564a'::uuid, '2026-12-24 22:59:19.949823+00:00'::timestamptz, 'Ada Example', 'revision.submitted', 'parts.partrevision', 'e921fee3-ffd1-4db1-a140-80bdba47b638', '1102-001 revision 2', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('f474f8f7d3ef46d48eb9cf5733cf4580'::uuid, '2026-12-24 22:59:19.971746+00:00'::timestamptz, 'Ben Example', 'revision.approved', 'parts.partrevision', 'e921fee3-ffd1-4db1-a140-80bdba47b638', '1102-001 revision 2',  E'{"notes": "", "Package": "0603", "revision": 1, "Resistance": "10 k\\u03a9", "description": "Resistor 10k"}'::jsonb,  E'{"notes": "Rated at 70 \\u00b0C", "Package": "0603", "revision": 2, "Resistance": "10 k\\u03a9", "description": "Resistor 10k 1%"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('581d4dc3a63549879b1902d379b5b4f7'::uuid, '2026-12-24 22:59:20.000869+00:00'::timestamptz, 'Ada Example', 'part.created', 'parts.part', 'ecde86cf-cc4b-4814-9e7a-0f4f6788c4b6', '1102-002', NULL,  E'{"notes": "", "origin": "Numbered by PartStudio", "Package": "0603", "revision": 1, "Resistance": "4.7 k\\u03a9", "description": "Resistor 4k7"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('68a6291b67884d8b9764508c0455c7c0'::uuid, '2026-12-24 22:59:20.020734+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', '0dcfe3fb-9273-4e49-9b66-387febd670de', 'Vishay CRCW0603-4K7 for 1102-002', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('4cd4e739389a4d5faebd05a212fe167d'::uuid, '2026-12-24 22:59:20.033863+00:00'::timestamptz, 'Ada Example', 'revision.submitted', 'parts.partrevision', '07e0ce9a-ff18-4861-ad60-7a7a2cbbc0b0', '1102-002 revision 1', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('aec169a02cba445c88ae2b07d1f03bd8'::uuid, '2026-12-24 22:59:20.052295+00:00'::timestamptz, 'Ben Example', 'revision.approved', 'parts.partrevision', '07e0ce9a-ff18-4861-ad60-7a7a2cbbc0b0', '1102-002 revision 1', NULL,  E'{"notes": "", "Package": "0603", "revision": 1, "Resistance": "4.7 k\\u03a9", "description": "Resistor 4k7"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('6edec8bd918d46ae957b9120c27efa28'::uuid, '2026-12-24 22:59:20.066871+00:00'::timestamptz, 'Ben Example', 'source.approved', 'sources.approvedsource', '0dcfe3fb-9273-4e49-9b66-387febd670de', 'Vishay CRCW0603-4K7 for 1102-002', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Together with revision 1'),
('f2c9828d1d0f437196cabd8f22a7f9aa'::uuid, '2026-12-24 22:59:20.087997+00:00'::timestamptz, 'Ben Example', 'source.removed', 'sources.approvedsource', '0dcfe3fb-9273-4e49-9b66-387febd670de', 'Vishay CRCW0603-4K7 for 1102-002', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Too expensive'),
('06ff9e154b084fc097e79c000b9bc846'::uuid, '2026-12-24 22:59:20.113734+00:00'::timestamptz, 'Ada Example', 'revision.started', 'parts.partrevision', '9142d140-ae76-4675-bba6-ad3f814c7be7', '1102-002 revision 2', NULL,  E'{"notes": "", "Package": "0603", "revision": 2, "Resistance": "4.7 k\\u03a9", "description": "Resistor 4k7"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Tighter tolerance'),
('0ea5bb0a630d4bf196a033edfc0a9f8a'::uuid, '2026-12-24 22:59:20.143325+00:00'::timestamptz, 'Ada Example', 'revision.edited', 'parts.partrevision', '9142d140-ae76-4675-bba6-ad3f814c7be7', '1102-002 revision 2',  E'{"notes": "", "Package": "0603", "revision": 2, "Resistance": "4.7 k\\u03a9", "description": "Resistor 4k7"}'::jsonb,  E'{"notes": "", "Package": "0603", "revision": 2, "Resistance": "4.7 k\\u03a9", "description": "Resistor 4k7 0.1%"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Tighter tolerance'),
('d6d5aa560deb4851928e6d0e5366314c'::uuid, '2026-12-24 22:59:20.160389+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', '272d9966-fa67-45d9-a592-c6a07aa119a1', 'Vishay CRCW0603-10K for 1102-002', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('37eda8bd336145b882e4d101b42ee479'::uuid, '2026-12-24 22:59:20.170902+00:00'::timestamptz, 'Ada Example', 'revision.submitted', 'parts.partrevision', '9142d140-ae76-4675-bba6-ad3f814c7be7', '1102-002 revision 2', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('e8b12f38f13540328ddfe7061e564426'::uuid, '2026-12-24 22:59:20.184357+00:00'::timestamptz, 'Ada Example', 'review.assigned', 'parts.partrevision', '9142d140-ae76-4675-bba6-ad3f814c7be7', '1102-002 revision 2', NULL, '{"reviewer": "Ben Example"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('71020218833a4e7abcd13d47150006f9'::uuid, '2026-12-24 22:59:20.198866+00:00'::timestamptz, 'Ada Example', 'review.assigned', 'parts.partrevision', '9142d140-ae76-4675-bba6-ad3f814c7be7', '1102-002 revision 2', NULL, '{"reviewer": "cora"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d5febaf9cd3b43fbbf5768a535dee9aa'::uuid, '2026-12-24 22:59:20.206793+00:00'::timestamptz, 'Ada Example', 'review.unassigned', 'parts.partrevision', '9142d140-ae76-4675-bba6-ad3f814c7be7', '1102-002 revision 2', '{"reviewer": "cora"}'::jsonb, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('8f54d4d6bea94152a580eecd82fafa3d'::uuid, '2026-12-24 22:59:20.225574+00:00'::timestamptz, 'Ada Example', 'review.assigned', 'parts.partrevision', '9142d140-ae76-4675-bba6-ad3f814c7be7', '1102-002 revision 2', NULL, '{"reviewer": "rescue"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('46e26753b9d3462eb98dd250f7bfa23e'::uuid, '2026-12-24 22:59:20.277344+00:00'::timestamptz, 'Ada Example', 'part.created', 'parts.part', 'debfddab-d7a9-47e1-88cf-78b9b8db3699', '1102-003', NULL,  E'{"notes": "", "origin": "Numbered by PartStudio", "Package": "0603", "revision": 1, "Resistance": "100 k\\u03a9", "description": "Resistor 100k"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('7cee33d6e0ae4308a8a24a4a55cd65ec'::uuid, '2026-12-24 22:59:20.297616+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', '27f9a1e1-4092-4ff4-86e2-8fdb3471db54', 'Vishay CRCW0603-10K for 1102-003', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Same series'),
('875a9872072b409ba8f406b3fe56e7a0'::uuid, '2026-12-24 22:59:20.310064+00:00'::timestamptz, 'Ada Example', 'revision.submitted', 'parts.partrevision', '8d4192b7-2b31-413d-81f4-d4487e293302', '1102-003 revision 1', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('be016d933eb34fe3b243a2431020cd9d'::uuid, '2026-12-24 22:59:20.319630+00:00'::timestamptz, 'Ben Example', 'revision.returned', 'parts.partrevision', '8d4192b7-2b31-413d-81f4-d4487e293302', '1102-003 revision 1', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Which power rating?'),
('52812b1b4ab44516b9dd4a276fa22eee'::uuid, '2026-12-24 22:59:20.345921+00:00'::timestamptz, 'Ada Example', 'part.created', 'parts.part', 'f941b9a2-c8c3-4566-add6-f7db2c44cd16', '1102-004', NULL,  E'{"notes": "", "origin": "Numbered by PartStudio", "Package": "0603", "revision": 1, "Resistance": "0 \\u03a9", "description": "Resistor 0R"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('3bb2f6dfecce437d9dd7cee4b0b6616b'::uuid, '2026-12-24 22:59:20.367147+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', '53458c24-f866-4b26-a496-3e0d6926c3bd', 'Vishay CRCW0603-4K7 for 1102-004', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('3dff6794a4174009b6e2211c9e51cd80'::uuid, '2026-12-24 22:59:20.378013+00:00'::timestamptz, 'Ada Example', 'revision.withdrawn', 'parts.partrevision', 'ab027c5c-e86a-45c1-883d-6bf4d31e5bd4', '1102-004 revision 1', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Exists already'),
('7c2a164cb82a4f4ab42f8d12cf3836a7'::uuid, '2026-12-24 22:59:20.394314+00:00'::timestamptz, 'Ada Example', 'source.withdrawn', 'sources.approvedsource', '53458c24-f866-4b26-a496-3e0d6926c3bd', 'Vishay CRCW0603-4K7 for 1102-004', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Exists already'),
('14e909b0391549f6940871a5f45e7bb3'::uuid, '2026-12-24 22:59:20.424009+00:00'::timestamptz, 'Ada Example', 'part.created', 'parts.part', '15b4834b-d218-4f23-8eaf-2a5a53929873', '1102-005', NULL,  E'{"notes": "", "origin": "Numbered by PartStudio", "Package": "0603", "revision": 1, "Resistance": "10 k\\u03a9", "description": "Resistor 10k 5%"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('a0cdf5a783e0495e8477c538c1792414'::uuid, '2026-12-24 22:59:20.436994+00:00'::timestamptz, 'Ada Example', 'revision.submitted', 'parts.partrevision', '57b7b861-a06c-415f-ac2b-75d4816f1b11', '1102-005 revision 1', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('0dfd4de06d984a6bb00b8aa2a9a95d53'::uuid, '2026-12-24 22:59:20.456426+00:00'::timestamptz, 'Ben Example', 'revision.approved', 'parts.partrevision', '57b7b861-a06c-415f-ac2b-75d4816f1b11', '1102-005 revision 1', NULL,  E'{"notes": "", "Package": "0603", "revision": 1, "Resistance": "10 k\\u03a9", "description": "Resistor 10k 5%"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('4b0da1d15eaf439697e77a68a377ba38'::uuid, '2026-12-24 22:59:20.477341+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', '69d666a3-b873-4089-9d16-098835cc1572', 'Vishay CRCW0603-4K7 for 1102-005', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('57a49a68e2644721aaeeb881a612c76b'::uuid, '2026-12-24 22:59:20.498913+00:00'::timestamptz, 'Ben Example', 'source.rejected', 'sources.approvedsource', '69d666a3-b873-4089-9d16-098835cc1572', 'Vishay CRCW0603-4K7 for 1102-005', NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Wrong value'),
('d8a7e0268df242bea50c65fef3e90550'::uuid, '2026-12-24 22:59:20.518055+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', '14310476-b7f7-4d46-af4b-990c78940d58', 'Yageo RC0603-10K for 1102-005', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d9cc9bb481664b168665c566c72dba67'::uuid, '2026-12-24 22:59:20.536656+00:00'::timestamptz, 'Ada Example', 'source.withdrawn', 'sources.approvedsource', '14310476-b7f7-4d46-af4b-990c78940d58', 'Yageo RC0603-10K for 1102-005', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Proposed by mistake'),
('f811dcb13dfe4b7e8cdda560cdaa3a82'::uuid, '2026-12-24 22:59:20.568065+00:00'::timestamptz, 'Ada Example', 'part.do_not_use', 'parts.part', '15b4834b-d218-4f23-8eaf-2a5a53929873', '1102-005', '{"do_not_use": "No", "replaced_by": ""}'::jsonb, '{"do_not_use": "Yes", "replaced_by": "1102-001"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '1% costs the same'),
('84be9d39109b43cd89701999ebd896b4'::uuid, '2026-12-24 22:59:20.612628+00:00'::timestamptz, 'rescue', 'part.created', 'parts.part', '49f08712-4207-4451-977e-9fea0e26b8fb', '1102-100', NULL,  E'{"notes": "", "origin": "Number from the previous library", "revision": 1, "Resistance": "1 M\\u03a9", "description": "Resistor 1M"}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, ''),
('c0f1201968b04f7d8b4b79291720dee8'::uuid, '2026-12-24 22:59:20.643833+00:00'::timestamptz, 'Ada Example', 'part.created', 'parts.part', 'dc66ac89-f8b9-406d-a6ba-b294f900312a', '1301-004', NULL, '{"notes": "", "origin": "Numbered by PartStudio", "revision": 1, "description": "Header 4 pins"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('4dc89f5bf79441a29cedbedb067d49ef'::uuid, '2026-12-24 22:59:20.661217+00:00'::timestamptz, 'Ada Example', 'revision.submitted', 'parts.partrevision', 'e3e3a5ff-06fa-4588-9b9a-d8ebfa224e4c', '1301-004 revision 1', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('27c569d0966f45e2bbea380db27d83d8'::uuid, '2026-12-24 22:59:20.676612+00:00'::timestamptz, 'Ben Example', 'revision.approved', 'parts.partrevision', 'e3e3a5ff-06fa-4588-9b9a-d8ebfa224e4c', '1301-004 revision 1', NULL, '{"notes": "", "revision": 1, "description": "Header 4 pins"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('117b0518471f4afb949dfcd95209f32f'::uuid, '2026-12-24 22:59:20.696674+00:00'::timestamptz, 'Ada Example', 'source.proposed', 'sources.approvedsource', 'a0e87882-e93e-4da1-b9c1-8a4f4f8c6b80', 'Example Magnetics T-100 for 1301-004', NULL, '{"restriction": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('4d73979b786b45afb3be74b0fb28e60d'::uuid, '2026-12-24 22:59:20.712742+00:00'::timestamptz, 'Ada Example', 'pcb.created', 'products.pcb', 'ed4acf31-72a8-4ea3-beb1-3d201a9f2e6e', 'Control board', NULL, '{"name": "Control board", "repository": "https://git.example.com/control", "description": "Measures and controls"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('309f2e07ca1b44aab8497d407c6efba6'::uuid, '2026-12-24 22:59:20.723506+00:00'::timestamptz, 'Ada Example', 'pcb.picture_set', 'products.pcb', 'ed4acf31-72a8-4ea3-beb1-3d201a9f2e6e', 'Control board', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('afeb27f34c81482db5063599d47eef70'::uuid, '2026-12-24 22:59:20.737054+00:00'::timestamptz, 'Ada Example', 'pcb.revision_started', 'products.pcbrevision', 'd987896d-3151-4876-b077-02eb8cfff1a1', 'Control board revision A', NULL, '{"revision": "A", "what_is_new": "First series", "tag_or_commit": "v1"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('142b1d6469474eaf829d99aaad487688'::uuid, '2026-12-24 22:59:20.770466+00:00'::timestamptz, 'Ada Example', 'pcb.bom_uploaded', 'products.pcbrevision', 'd987896d-3151-4876-b077-02eb8cfff1a1', 'Control board revision A', NULL, '{"file": "A.csv", "lines": 3, "checksum": "9201a3934727", "not_fitted": 0}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('5a41b75cf7d048a5ada77b962924b7b4'::uuid, '2026-12-24 22:59:20.808515+00:00'::timestamptz, 'Ada Example', 'pcb.file_added', 'products.pcbrevision', 'd987896d-3151-4876-b077-02eb8cfff1a1', 'Control board revision A', NULL, '{"file": "gerber.zip", "kind": "PCB fabrication", "checksum": "64ed3c0c7382"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('1dede50fa12e46f5be4d583b9eabb552'::uuid, '2026-12-24 22:59:20.826267+00:00'::timestamptz, 'Ben Example', 'pcb.released', 'products.pcbrevision', 'd987896d-3151-4876-b077-02eb8cfff1a1', 'Control board revision A', NULL, '{"revision": "A"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'Built 20 pieces'),
('e97c8c8755574526935e346dbd43cb13'::uuid, '2026-12-24 22:59:20.850797+00:00'::timestamptz, 'Ada Example', 'pcb.revision_started', 'products.pcbrevision', '75bae58e-b8e7-45c0-a9e1-f517781419ff', 'Control board revision B', NULL, '{"revision": "B", "what_is_new": "More filtering", "tag_or_commit": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('a25b8c25ff9e477194a4130c4f608754'::uuid, '2026-12-24 22:59:20.885813+00:00'::timestamptz, 'Ada Example', 'pcb.bom_uploaded', 'products.pcbrevision', '75bae58e-b8e7-45c0-a9e1-f517781419ff', 'Control board revision B', NULL, '{"file": "B.csv", "lines": 3, "checksum": "44b8ae51bc69", "not_fitted": 0}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('db1e13ac08b84fd2b76cb4d2443ca8b6'::uuid, '2026-12-24 22:59:20.906631+00:00'::timestamptz, 'Ada Example', 'pcb.file_added', 'products.pcbrevision', '75bae58e-b8e7-45c0-a9e1-f517781419ff', 'Control board revision B', NULL, '{"file": "gerber.zip", "kind": "PCB fabrication", "checksum": "98cb44193371"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d2a215cb8ab548d39d16bd5df9e465b6'::uuid, '2026-12-24 22:59:20.914213+00:00'::timestamptz, 'Ada Example', 'pcb.submitted', 'products.pcbrevision', '75bae58e-b8e7-45c0-a9e1-f517781419ff', 'Control board revision B', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('c80215eb51de4a49b85ad0b3a4781bad'::uuid, '2026-12-24 22:59:20.924217+00:00'::timestamptz, 'Ben Example', 'pcb.released', 'products.pcbrevision', '75bae58e-b8e7-45c0-a9e1-f517781419ff', 'Control board revision B', NULL, '{"revision": "B"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, ''),
('d5bfde9c5f3f45ef92a600d63e8b64d9'::uuid, '2026-12-24 22:59:20.938026+00:00'::timestamptz, 'Ada Example', 'pcb.revision_started', 'products.pcbrevision', '7fbb2867-074c-44d0-a850-229ff9046fa0', 'Control board revision C', NULL, '{"revision": "C", "what_is_new": "", "tag_or_commit": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d9f6f682421e47e9baaf02ec6d64e906'::uuid, '2026-12-24 22:59:20.959181+00:00'::timestamptz, 'Ada Example', 'pcb.bom_uploaded', 'products.pcbrevision', '7fbb2867-074c-44d0-a850-229ff9046fa0', 'Control board revision C', NULL, '{"file": "C.csv", "lines": 3, "checksum": "9201a3934727", "not_fitted": 0}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d6e95ee6e3d64fe988bce90b58266f69'::uuid, '2026-12-24 22:59:20.976192+00:00'::timestamptz, 'Ada Example', 'pcb.file_added', 'products.pcbrevision', '7fbb2867-074c-44d0-a850-229ff9046fa0', 'Control board revision C', NULL, '{"file": "gerber.zip", "kind": "PCB fabrication", "checksum": "05e8d7306b3a"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('a124d956601f400094598f6d9b3127b5'::uuid, '2026-12-24 22:59:20.988151+00:00'::timestamptz, 'Ada Example', 'pcb.discarded', 'products.pcbrevision', '7fbb2867-074c-44d0-a850-229ff9046fa0', 'Control board revision C', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Wrong branch'),
('7196fdac4c9e49e687d7ff7835b6943a'::uuid, '2026-12-24 22:59:21.003432+00:00'::timestamptz, 'Ada Example', 'pcb.revision_started', 'products.pcbrevision', '260aa68c-144f-493d-b5ba-6169ada0f102', 'Control board revision C', NULL, '{"revision": "C", "what_is_new": "Quieter", "tag_or_commit": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d945d4672dec4a1ca85ae4fc4176d2fe'::uuid, '2026-12-24 22:59:21.033943+00:00'::timestamptz, 'Ada Example', 'pcb.bom_uploaded', 'products.pcbrevision', '260aa68c-144f-493d-b5ba-6169ada0f102', 'Control board revision C', NULL, '{"file": "C.csv", "lines": 4, "checksum": "f797ad31befd", "not_fitted": 0}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('dfea627f381541659a9cc9b4b3644b5d'::uuid, '2026-12-24 22:59:21.049514+00:00'::timestamptz, 'Ada Example', 'pcb.file_added', 'products.pcbrevision', '260aa68c-144f-493d-b5ba-6169ada0f102', 'Control board revision C', NULL, '{"file": "gerber.zip", "kind": "PCB fabrication", "checksum": "05e8d7306b3a"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('c8de9b90252b4a3582e09c89dfaab142'::uuid, '2026-12-24 22:59:21.057122+00:00'::timestamptz, 'Ada Example', 'pcb.submitted', 'products.pcbrevision', '260aa68c-144f-493d-b5ba-6169ada0f102', 'Control board revision C', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('d7f0bdfcd4394d0f82fe0d6a3edb97e1'::uuid, '2026-12-24 22:59:21.067842+00:00'::timestamptz, 'Ada Example', 'review.assigned', 'products.pcbrevision', '260aa68c-144f-493d-b5ba-6169ada0f102', 'Control board revision C', NULL, '{"reviewer": "Ben Example"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('c4db72f579f64d3d95504f07b9a34e42'::uuid, '2026-12-24 22:59:21.123029+00:00'::timestamptz, 'Ada Example', 'pcb.bom_downloaded', 'products.pcbrevision', '75bae58e-b8e7-45c0-a9e1-f517781419ff', 'Control board revision B', NULL, '{"file": "Control board B BOM 2026-12-24.xlsx", "checksum": "33f96ef89b7e"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('73a3b8b4320f4b8eaea746f15262fe6a'::uuid, '2026-12-24 22:59:21.128389+00:00'::timestamptz, 'Ada Example', 'pcb.created', 'products.pcb', 'e13770af-6263-461d-9330-5562002b3268', 'Power board', NULL, '{"name": "Power board", "repository": "", "description": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('25f3751f37d04d04900be49d6e6c0257'::uuid, '2026-12-24 22:59:21.145841+00:00'::timestamptz, 'Ada Example', 'pcb.revision_started', 'products.pcbrevision', '23fdea2b-b3b1-407e-a1a0-fb760551e97d', 'Power board revision A', NULL, '{"revision": "A", "what_is_new": "", "tag_or_commit": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('74638bbbdc704d6199b734113d55f374'::uuid, '2026-12-24 22:59:21.188238+00:00'::timestamptz, 'Ada Example', 'pcb.bom_uploaded', 'products.pcbrevision', '23fdea2b-b3b1-407e-a1a0-fb760551e97d', 'Power board revision A', NULL, '{"file": "A.csv", "lines": 3, "checksum": "9201a3934727", "not_fitted": 0}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('5cdb921244ac418581c45f2a1abdd17d'::uuid, '2026-12-24 22:59:21.214258+00:00'::timestamptz, 'Ada Example', 'pcb.file_added', 'products.pcbrevision', '23fdea2b-b3b1-407e-a1a0-fb760551e97d', 'Power board revision A', NULL, '{"file": "gerber.zip", "kind": "PCB fabrication", "checksum": "64ed3c0c7382"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('4d77819492b842aa874b9451c22950fc'::uuid, '2026-12-24 22:59:21.245318+00:00'::timestamptz, 'Ada Example', 'product.created', 'products.product', '2371cc4a-7476-4794-8b27-66b7732e7907', 'MV 10', NULL, '{"name": "MV 10", "tags": ["Drives", "Medium voltage"], "lifecycle": "Active", "description": "Drive 10 kW"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('12b4eb4e30ef411ab7b29d5588d35b17'::uuid, '2026-12-24 22:59:21.255102+00:00'::timestamptz, 'Ada Example', 'product.picture_set', 'products.product', '2371cc4a-7476-4794-8b27-66b7732e7907', 'MV 10', NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('0637abe2ecef4827ad5f7cea553a3578'::uuid, '2026-12-24 22:59:21.277877+00:00'::timestamptz, 'Ada Example', 'product.pcb_added', 'products.product', '2371cc4a-7476-4794-8b27-66b7732e7907', 'MV 10', NULL, '{"pcb": "Control board", "quantity": 2}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('c551e53b17944dbab9b19bf9c8eb8574'::uuid, '2026-12-24 22:59:21.298368+00:00'::timestamptz, 'Ada Example', 'product.pcb_added', 'products.product', '2371cc4a-7476-4794-8b27-66b7732e7907', 'MV 10', NULL, '{"pcb": "Power board", "quantity": 1}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('55b6e97f013a445291cb1642e2e0e1c1'::uuid, '2026-12-24 22:59:21.316875+00:00'::timestamptz, 'Ada Example', 'product.part_added', 'products.product', '2371cc4a-7476-4794-8b27-66b7732e7907', 'MV 10', NULL, '{"part": "1102-001", "quantity": "1.5"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('8b5e7aaf25164a749eadadfca0bb76f3'::uuid, '2026-12-24 22:59:21.332194+00:00'::timestamptz, 'Ada Example', 'product.pcb_changed', 'products.product', '2371cc4a-7476-4794-8b27-66b7732e7907', 'MV 10', '{"pcb": "Control board", "quantity": 2}'::jsonb, '{"pcb": "Control board", "quantity": 1}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Control board: Counted twice'),
('72741795d95647799862e681158cf108'::uuid, '2026-12-24 22:59:21.342131+00:00'::timestamptz, 'Ada Example', 'product.created', 'products.product', '37f4b36f-8de6-48af-ba5c-8e538499c05b', 'LV 1', NULL, '{"name": "LV 1", "tags": ["Drives"], "lifecycle": "Discontinued", "description": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('fb5b1c04d5d84a5a9de19093de44e034'::uuid, '2026-12-24 22:59:21.359078+00:00'::timestamptz, 'Ada Example', 'product.pcb_added', 'products.product', '37f4b36f-8de6-48af-ba5c-8e538499c05b', 'LV 1', NULL, '{"pcb": "Control board", "quantity": 1}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('5ac3143f66314928b0e88badf9edcbbf'::uuid, '2026-12-24 22:59:21.371822+00:00'::timestamptz, 'Ada Example', 'quote.added', 'costs.quote', 'd05125dd-0731-45bd-8812-a29d99565ffb', 'Vishay Q-1', NULL, '{"for": "Vishay CRCW0603-10K", "date": "2026-05-01", "supplier": "Vishay", "valid_until": "", "offer_number": "Q-1"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('76373ddc6f6a47429fcadd35a940426e'::uuid, '2026-12-24 22:59:21.379570+00:00'::timestamptz, 'Ada Example', 'quote.added', 'costs.quote', '142b875a-28e5-4504-a6b1-935fc1a36236', 'EMS One 2026-05-02', NULL, '{"for": "1301-004", "date": "2026-05-02", "supplier": "EMS One", "valid_until": "2026-06-01", "offer_number": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('a03324beadb44e8db13a13890522627c'::uuid, '2026-12-24 22:59:21.399567+00:00'::timestamptz, 'Ada Example', 'quote.imported', 'costs.quote', 'e09297d5-28a5-4812-a781-bd7a762daf55', 'EMS One 2026-07-01', NULL, '{"date": "2026-07-01", "file": "list.csv", "prices": 1, "supplier": "EMS One", "valid_until": "", "offer_number": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('b6d66150cf1944d384fcc6598bdce331'::uuid, '2026-12-24 22:59:21.406261+00:00'::timestamptz, 'Ada Example', 'quote.added', 'costs.quote', '147d4d60-b76e-4177-a200-57c437a62985', 'Yageo 2026-05-01', NULL, '{"for": "Yageo RC0603-10K", "date": "2026-05-01", "supplier": "Yageo", "valid_until": "", "offer_number": ""}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('2e46b2dd88634f3c8f315f795a77bb97'::uuid, '2026-12-24 22:59:21.409868+00:00'::timestamptz, 'Ada Example', 'quote.removed', 'costs.quote', '147d4d60-b76e-4177-a200-57c437a62985', 'Yageo 2026-05-01', '{"date": "2026-05-01", "supplier": "Yageo", "valid_until": "", "offer_number": ""}'::jsonb, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Wrong currency'),
('c108a1826e7447429a78100b91798058'::uuid, '2026-12-24 22:59:21.420457+00:00'::timestamptz, 'Ada Example', 'purchase.added', 'costs.purchase', '9e28e79c-732b-4a4f-9929-72e944af9ce7', 'EMS One PO-1 for Control board revision B', NULL, '{"ems": "EMS One", "date": "2026-08-01", "boards": 50, "order_number": "PO-1"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('681093f2548046ee84d307b98182823c'::uuid, '2026-12-24 22:59:21.430826+00:00'::timestamptz, 'Ada Example', 'purchase.added', 'costs.purchase', '180ecf75-58f2-4293-8d45-c34300adc06f', 'EMS One PO-2 for Control board revision A', NULL, '{"ems": "EMS One", "date": "2026-09-01", "boards": 50, "order_number": "PO-2"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid, ''),
('5f5b3dfb3c0e4e9ba536b43ad56bd3fa'::uuid, '2026-12-24 22:59:21.440469+00:00'::timestamptz, 'Ada Example', 'purchase.removed', 'costs.purchase', '180ecf75-58f2-4293-8d45-c34300adc06f', 'EMS One PO-2 for Control board revision A', '{"ems": "EMS One", "date": "2026-09-01", "boards": 50, "order_number": "PO-2"}'::jsonb, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'Belongs to another board'),
('b3a369cb12364803b7abe7ba7a74ae26'::uuid, '2026-12-24 22:59:21.447359+00:00'::timestamptz, 'rescue', 'provider.changed', 'prices.provider', 'digikey', 'DigiKey', '{"enabled": false, "cache_hours": 24}'::jsonb, '{"enabled": false, "cache_hours": 12}'::jsonb, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, '');

CREATE TABLE connections_allowedprivilege ("id" bigint, "privilege" character varying(50));
INSERT INTO connections_allowedprivilege VALUES
(1, 'part.view'),
(2, 'product.view'),
(3, 'cost.view');

CREATE TABLE connections_connection ("id" uuid, "name" character varying(255), "created_at" timestamp with time zone, "last_used_at" timestamp with time zone, "application_id" bigint, "user_id" uuid);

CREATE TABLE connections_connectionprivilege ("id" bigint, "privilege" character varying(50), "connection_id" uuid);

CREATE TABLE costs_exchangerate ("currency" character varying(3), "rate" numeric(14,6), "published_on" date);
INSERT INTO costs_exchangerate VALUES
('USD', 1.100000, '2026-12-01'::date);

CREATE TABLE costs_purchase ("id" uuid, "supplier" character varying(150), "reference" character varying(100), "ordered_on" date, "quantity" integer, "price" numeric(14,4), "currency" character varying(3), "created_at" timestamp with time zone, "removed_at" timestamp with time zone, "created_by_id" uuid, "revision_id" uuid);
INSERT INTO costs_purchase VALUES
('180ecf7558f242938d45c34300adc06f'::uuid, 'EMS One', 'PO-2', '2026-09-01'::date, 50, 41.5000, 'EUR', '2026-12-24 22:59:21.428632+00:00'::timestamptz, '2026-12-24 22:59:21.436140+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'd987896d31514876b07702eb8cfff1a1'::uuid),
('9e28e79c732b4a4f992972e944af9ce7'::uuid, 'EMS One', 'PO-1', '2026-08-01'::date, 50, 41.5000, 'EUR', '2026-12-24 22:59:21.417420+00:00'::timestamptz, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '75bae58eb8e745c0a9e1f517781419ff'::uuid);

CREATE TABLE costs_quote ("id" uuid, "kind" character varying(10), "supplier" character varying(150), "supplier_key" character varying(150), "reference" character varying(100), "quoted_on" date, "valid_until" date, "currency" character varying(3), "file_name" character varying(200), "skipped" jsonb, "created_at" timestamp with time zone, "removed_at" timestamp with time zone, "created_by_id" uuid, "file_id" character varying(64));
INSERT INTO costs_quote VALUES
('142b875a28e54504a6b1935fc1a36236'::uuid, 'ems', 'EMS One', 'emsone', '', '2026-05-02'::date, '2026-06-01'::date, 'USD', '', '[]'::jsonb, '2026-12-24 22:59:21.377598+00:00'::timestamptz, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL),
('147d4d60b76e4177a20057c437a62985'::uuid, 'offer', 'Yageo', 'yageo', '', '2026-05-01'::date, NULL, 'EUR', '', '[]'::jsonb, '2026-12-24 22:59:21.404637+00:00'::timestamptz, '2026-12-24 22:59:21.408846+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL),
('d05125dd073145bd8812a29d99565ffb'::uuid, 'offer', 'Vishay', 'vishay', 'Q-1', '2026-05-01'::date, NULL, 'EUR', '', '[]'::jsonb, '2026-12-24 22:59:21.367572+00:00'::timestamptz, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL),
('e09297d528a54812a781bd7a762daf55'::uuid, 'ems', 'EMS One', 'emsone', '', '2026-07-01'::date, NULL, 'EUR', 'list.csv', '["Row 3: MPN NOPE-1 is not in PartStudio."]'::jsonb, '2026-12-24 22:59:21.397479+00:00'::timestamptz, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '1448f6b37df17749ecf6cc36f4cdc3afafbab2780c4c5500f1135c61f5120585');

CREATE TABLE costs_quoteprice ("id" bigint, "quantity" integer, "price" numeric(18,8), "manufacturer_part_id" uuid, "part_id" uuid, "quote_id" uuid);
INSERT INTO costs_quoteprice VALUES
(1, 1, 0.01000000, 'eb9dfbade7b64664aae0f878bcc53747'::uuid, NULL, 'd05125dd073145bd8812a29d99565ffb'::uuid),
(2, 1000, 0.00400000, 'eb9dfbade7b64664aae0f878bcc53747'::uuid, NULL, 'd05125dd073145bd8812a29d99565ffb'::uuid),
(3, 1, 0.50000000, NULL, 'dc66ac89f8b9406da6bab294f900312a'::uuid, '142b875a28e54504a6b1935fc1a36236'::uuid),
(4, 1, 0.02000000, NULL, '7e3feb901a5e49b588d9eb94df049ac9'::uuid, 'e09297d528a54812a781bd7a762daf55'::uuid),
(5, 1, 99.00000000, '8a6ae6d832b1427dbe72e58d69ecd125'::uuid, NULL, '147d4d60b76e4177a20057c437a62985'::uuid);

CREATE TABLE django_migrations ("id" bigint, "app" character varying(255), "name" character varying(255), "applied" timestamp with time zone);
INSERT INTO django_migrations VALUES
(15, 'accounts', '0001_initial', '2026-12-24 22:59:09.602711+00:00'::timestamptz),
(25, 'accounts', '0002_starting_roles', '2026-12-24 22:59:09.731351+00:00'::timestamptz),
(26, 'accounts', '0003_alter_roleprivilege_privilege', '2026-12-24 22:59:09.735554+00:00'::timestamptz),
(27, 'accounts', '0004_alter_roleprivilege_privilege', '2026-12-24 22:59:09.739693+00:00'::timestamptz),
(28, 'accounts', '0005_price_manage', '2026-12-24 22:59:09.754674+00:00'::timestamptz),
(29, 'accounts', '0006_products', '2026-12-24 22:59:09.757341+00:00'::timestamptz),
(30, 'accounts', '0007_product_roles', '2026-12-24 22:59:09.802821+00:00'::timestamptz),
(31, 'accounts', '0008_costs', '2026-12-24 22:59:09.809114+00:00'::timestamptz),
(32, 'accounts', '0009_cost_roles', '2026-12-24 22:59:09.943549+00:00'::timestamptz),
(33, 'accounts', '0010_avatars', '2026-12-24 22:59:09.961323+00:00'::timestamptz),
(34, 'accounts', '0011_mpn_approval', '2026-12-24 22:59:09.964493+00:00'::timestamptz),
(35, 'accounts', '0012_product_privilege', '2026-12-24 22:59:09.968401+00:00'::timestamptz),
(36, 'audit', '0001_initial', '2026-12-24 22:59:09.986294+00:00'::timestamptz),
(37, 'audit', '0002_append_only', '2026-12-24 22:59:09.989601+00:00'::timestamptz),
(38, 'audit', '0003_reason', '2026-12-24 22:59:09.998300+00:00'::timestamptz),
(39, 'audit', '0004_searchable', '2026-12-24 22:59:10.010739+00:00'::timestamptz),
(41, 'connections', '0001_initial', '2026-12-24 22:59:10.153808+00:00'::timestamptz),
(42, 'connections', '0002_first_rules', '2026-12-24 22:59:10.173438+00:00'::timestamptz),
(43, 'connections', '0003_mpn_approval', '2026-12-24 22:59:10.178111+00:00'::timestamptz),
(44, 'connections', '0004_product_privilege', '2026-12-24 22:59:10.186322+00:00'::timestamptz),
(45, 'parts', '0001_initial', '2026-12-24 22:59:10.313962+00:00'::timestamptz),
(46, 'parts', '0002_protect_history', '2026-12-24 22:59:10.317438+00:00'::timestamptz),
(47, 'sources', '0001_initial', '2026-12-24 22:59:10.455728+00:00'::timestamptz),
(48, 'sources', '0002_protect_history', '2026-12-24 22:59:10.462700+00:00'::timestamptz),
(49, 'sources', '0003_reason', '2026-12-24 22:59:10.489138+00:00'::timestamptz),
(50, 'sources', '0004_rohs', '2026-12-24 22:59:10.510984+00:00'::timestamptz),
(51, 'files', '0001_initial', '2026-12-24 22:59:10.520913+00:00'::timestamptz),
(52, 'products', '0001_products', '2026-12-24 22:59:10.787930+00:00'::timestamptz),
(53, 'products', '0002_protect_released', '2026-12-24 22:59:10.791786+00:00'::timestamptz),
(54, 'parts', '0003_parameters', '2026-12-24 22:59:10.864905+00:00'::timestamptz),
(55, 'parts', '0004_protect_values', '2026-12-24 22:59:10.868866+00:00'::timestamptz),
(56, 'costs', '0001_initial', '2026-12-24 22:59:10.995401+00:00'::timestamptz),
(57, 'costs', '0002_published_rates', '2026-12-24 22:59:11.000287+00:00'::timestamptz),
(79, 'parts', '0005_waiting', '2026-12-24 22:59:13.252695+00:00'::timestamptz),
(80, 'parts', '0006_do_not_use', '2026-12-24 22:59:13.374011+00:00'::timestamptz),
(81, 'prices', '0001_initial', '2026-12-24 22:59:13.384438+00:00'::timestamptz),
(82, 'prices', '0002_initial', '2026-12-24 22:59:13.447597+00:00'::timestamptz),
(83, 'prices', '0003_providers', '2026-12-24 22:59:13.474177+00:00'::timestamptz),
(84, 'prices', '0004_farnell', '2026-12-24 22:59:13.506332+00:00'::timestamptz),
(85, 'prices', '0005_help_text', '2026-12-24 22:59:13.509324+00:00'::timestamptz),
(86, 'products', '0003_product_picture', '2026-12-24 22:59:13.542287+00:00'::timestamptz),
(87, 'products', '0004_waiting', '2026-12-24 22:59:13.597712+00:00'::timestamptz),
(88, 'products', '0005_families_to_tags', '2026-12-24 22:59:13.662510+00:00'::timestamptz),
(89, 'products', '0006_remove_families', '2026-12-24 22:59:13.718249+00:00'::timestamptz),
(90, 'products', '0007_pcb_not_pinned', '2026-12-24 22:59:13.757228+00:00'::timestamptz),
(91, 'products', '0008_pcb_picture', '2026-12-24 22:59:13.791405+00:00'::timestamptz),
(92, 'products', '0009_product_part', '2026-12-24 22:59:13.826162+00:00'::timestamptz),
(93, 'products', '0010_product_lifecycle', '2026-12-24 22:59:13.837068+00:00'::timestamptz),
(94, 'products', '0011_pcb_editors', '2026-12-24 22:59:13.897405+00:00'::timestamptz),
(95, 'products', '0012_kept_boms_and_discarded', '2026-12-24 22:59:14.085352+00:00'::timestamptz),
(96, 'products', '0013_protect_discarded', '2026-12-24 22:59:14.088881+00:00'::timestamptz),
(97, 'sources', '0005_mpn_approval', '2026-12-24 22:59:14.383953+00:00'::timestamptz),
(98, 'reviews', '0001_initial', '2026-12-24 22:59:14.477715+00:00'::timestamptz),
(99, 'reviews', '0002_keep_comments', '2026-12-24 22:59:14.480668+00:00'::timestamptz),
(100, 'reviews', '0003_mpn_approval', '2026-12-24 22:59:14.644656+00:00'::timestamptz),
(108, 'sources', '0006_manufacturer_keys', '2026-12-24 22:59:14.949619+00:00'::timestamptz),
(109, 'sources', '0007_custom_made', '2026-12-24 22:59:14.977980+00:00'::timestamptz),
(110, 'sources', '0008_discarded', '2026-12-24 22:59:14.997286+00:00'::timestamptz);

CREATE TABLE files_storedfile ("sha256" character varying(64), "size" bigint, "created_at" timestamp with time zone);
INSERT INTO files_storedfile VALUES
('05e8d7306b3a8130049cabf572ebccbd3e413e2f603fea08042a0e3186180a99', 8, '2026-12-24 22:59:20.964075+00:00'::timestamptz),
('1448f6b37df17749ecf6cc36f4cdc3afafbab2780c4c5500f1135c61f5120585', 47, '2026-12-24 22:59:21.391725+00:00'::timestamptz),
('33f96ef89b7eba992463fc1faaadeaa676d62b3d07400c78402d306dade9f702', 5567, '2026-12-24 22:59:21.118055+00:00'::timestamptz),
('44b8ae51bc69fb5c7395461b7bcab1839cec8e109eed3823c20b993443147bed', 60, '2026-12-24 22:59:20.861329+00:00'::timestamptz),
('64ed3c0c7382687c511a1bf755f21f82cffb26291e345c177c82261feaf6a043', 8, '2026-12-24 22:59:20.777705+00:00'::timestamptz),
('9201a3934727dff414386d72a3411e89379b2145ac51e6ff60ff98188421045b', 57, '2026-12-24 22:59:20.744435+00:00'::timestamptz),
('98cb44193371cd372306aee401b2a64ade5035f49aba27acef1e636537a97947', 8, '2026-12-24 22:59:20.892330+00:00'::timestamptz),
('f797ad31befd8c35429614c843d5fe5926bb40d7946a25b89784f699ebb77885', 71, '2026-12-24 22:59:21.008222+00:00'::timestamptz);

CREATE TABLE parts_category ("id" uuid, "code" character varying(4), "name" character varying(100), "description" character varying(300), "active" boolean, "next_number" integer);
INSERT INTO parts_category VALUES
('1a3abbf193b94b3cbc0961b61548b111'::uuid, '1102', 'Resistors', 'Fixed resistors', true, 6),
('23f19ec700ce4a29b9fa4272da3a2d0d'::uuid, '1301', 'Connectors', '', true, 5);

CREATE TABLE parts_numberreservation ("id" uuid, "first" integer, "last" integer, "reason" character varying(200), "created_at" timestamp with time zone, "closed_at" timestamp with time zone, "category_id" uuid);
INSERT INTO parts_numberreservation VALUES
('2fd32944812743b4a08b424b3b6c0eea'::uuid, 1, 3, 'Sketches', '2026-12-24 22:59:19.352364+00:00'::timestamptz, '2026-12-24 22:59:19.356684+00:00'::timestamptz, '23f19ec700ce4a29b9fa4272da3a2d0d'::uuid),
('83717994f6534b9bb86252393f28559b'::uuid, 100, 120, 'Old library', '2026-12-24 22:59:19.339880+00:00'::timestamptz, NULL, '1a3abbf193b94b3cbc0961b61548b111'::uuid);

CREATE TABLE parts_parameter ("id" uuid, "name" character varying(60), "kind" character varying(10), "unit" character varying(10), "choices" jsonb, "required" boolean, "active" boolean, "position" integer, "category_id" uuid);
INSERT INTO parts_parameter VALUES
('50548abc9aec4c3886376a3db4a86b6a'::uuid, 'Resistance', 'number', 'Ω', '[]'::jsonb, true, true, 1, '1a3abbf193b94b3cbc0961b61548b111'::uuid),
('d228089ed5954b9da6eb2e168180f8c1'::uuid, 'Package', 'choice', '', '["0402", "0603"]'::jsonb, false, true, 2, '1a3abbf193b94b3cbc0961b61548b111'::uuid);

CREATE TABLE parts_parametervalue ("id" uuid, "text" character varying(200), "number" numeric(36,18), "parameter_id" uuid, "revision_id" uuid);
INSERT INTO parts_parametervalue VALUES
('06a1b9505af64965a087d878e547d58f'::uuid, '1M', 1000000.000000000000000000, '50548abc9aec4c3886376a3db4a86b6a'::uuid, '779f6652cdf14825b10c2a939a4c728f'::uuid),
('09b1e692663443a2895ed8f80d5274b8'::uuid, '0603', NULL, 'd228089ed5954b9da6eb2e168180f8c1'::uuid, '07e0ce9aff184861ad607a7a2cbbc0b0'::uuid),
('319b521699c146359011eda10451ca89'::uuid, '0603', NULL, 'd228089ed5954b9da6eb2e168180f8c1'::uuid, '57b7b861a06c415fac2b75d4816f1b11'::uuid),
('51ebf81e45864af191b61be04ba83875'::uuid, '0603', NULL, 'd228089ed5954b9da6eb2e168180f8c1'::uuid, '995143e7a96e440494e9d12ba1af8371'::uuid),
('56bb806879874aad87b1b4dc561f0469'::uuid, '10k', 10000.000000000000000000, '50548abc9aec4c3886376a3db4a86b6a'::uuid, '995143e7a96e440494e9d12ba1af8371'::uuid),
('5d7266b07af84d7dbfca5e89d804ad2e'::uuid, '4k7', 4700.000000000000000000, '50548abc9aec4c3886376a3db4a86b6a'::uuid, '07e0ce9aff184861ad607a7a2cbbc0b0'::uuid),
('8e7f545e79bd43d9b1630b47994ef031'::uuid, '0603', NULL, 'd228089ed5954b9da6eb2e168180f8c1'::uuid, 'ab027c5ce86a45c1883d6bf4d31e5bd4'::uuid),
('a8e419decfe74b3489ae0e0d5ff78eb8'::uuid, '100k', 100000.000000000000000000, '50548abc9aec4c3886376a3db4a86b6a'::uuid, '8d4192b72b31413d81f4d4487e293302'::uuid),
('b683e179e5be4c65836d0273572dc025'::uuid, '0603', NULL, 'd228089ed5954b9da6eb2e168180f8c1'::uuid, '9142d140ae764675bba6ad3f814c7be7'::uuid),
('bf905e807ed54841bb84410d8c502b21'::uuid, '0603', NULL, 'd228089ed5954b9da6eb2e168180f8c1'::uuid, 'e921fee3ffd14db1a14080bdba47b638'::uuid),
('d73da10c974c4863befa1d39ee3371ca'::uuid, '10k', 10000.000000000000000000, '50548abc9aec4c3886376a3db4a86b6a'::uuid, 'e921fee3ffd14db1a14080bdba47b638'::uuid),
('d97272c9ff5b4878ba714a41d3e1e054'::uuid, '0', 0E-18, '50548abc9aec4c3886376a3db4a86b6a'::uuid, 'ab027c5ce86a45c1883d6bf4d31e5bd4'::uuid),
('dd2ac495521a415890848ea10c463a76'::uuid, '0603', NULL, 'd228089ed5954b9da6eb2e168180f8c1'::uuid, '8d4192b72b31413d81f4d4487e293302'::uuid),
('e7476e95385c4b5f990ce76ffec20709'::uuid, '4k7', 4700.000000000000000000, '50548abc9aec4c3886376a3db4a86b6a'::uuid, '9142d140ae764675bba6ad3f814c7be7'::uuid),
('ff5901147b7a4d80af0eb2a85046612e'::uuid, '10k', 10000.000000000000000000, '50548abc9aec4c3886376a3db4a86b6a'::uuid, '57b7b861a06c415fac2b75d4816f1b11'::uuid);

CREATE TABLE parts_part ("id" uuid, "kpn" character varying(20), "number" integer, "origin" character varying(10), "created_at" timestamp with time zone, "category_id" uuid, "created_by_id" uuid, "current_id" uuid, "do_not_use" boolean, "do_not_use_reason" character varying(300), "replaced_by_id" uuid);
INSERT INTO parts_part VALUES
('15b4834bd2184f238eaf2a5a53929873'::uuid, '1102-005', 5, 'automatic', '2026-12-24 22:59:20.400768+00:00'::timestamptz, '1a3abbf193b94b3cbc0961b61548b111'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '57b7b861a06c415fac2b75d4816f1b11'::uuid, true, '1% costs the same', '7e3feb901a5e49b588d9eb94df049ac9'::uuid),
('49f0871242074451977e9fea0e26b8fb'::uuid, '1102-100', 100, 'existing', '2026-12-24 22:59:20.580585+00:00'::timestamptz, '1a3abbf193b94b3cbc0961b61548b111'::uuid, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, NULL, false, '', NULL),
('7e3feb901a5e49b588d9eb94df049ac9'::uuid, '1102-001', 1, 'automatic', '2026-12-24 22:59:19.742788+00:00'::timestamptz, '1a3abbf193b94b3cbc0961b61548b111'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'e921fee3ffd14db1a14080bdba47b638'::uuid, false, '', NULL),
('dc66ac89f8b9406da6bab294f900312a'::uuid, '1301-004', 4, 'automatic', '2026-12-24 22:59:20.622722+00:00'::timestamptz, '23f19ec700ce4a29b9fa4272da3a2d0d'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'e3e3a5ff06fa45889b9ad8ebfa224e4c'::uuid, false, '', NULL),
('debfddabd7a947e188cf78b9b8db3699'::uuid, '1102-003', 3, 'automatic', '2026-12-24 22:59:20.250881+00:00'::timestamptz, '1a3abbf193b94b3cbc0961b61548b111'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL, false, '', NULL),
('ecde86cfcc4b48149e7a0f4f6788c4b6'::uuid, '1102-002', 2, 'automatic', '2026-12-24 22:59:19.982213+00:00'::timestamptz, '1a3abbf193b94b3cbc0961b61548b111'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '07e0ce9aff184861ad607a7a2cbbc0b0'::uuid, false, '', NULL),
('f941b9a2c8c34566add6f7db2c44cd16'::uuid, '1102-004', 4, 'automatic', '2026-12-24 22:59:20.327012+00:00'::timestamptz, '1a3abbf193b94b3cbc0961b61548b111'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL, false, '', NULL);

CREATE TABLE parts_partrevision ("id" uuid, "revision" integer, "state" character varying(10), "description" character varying(200), "notes" text, "change_reason" character varying(300), "version" integer, "created_at" timestamp with time zone, "submitted_at" timestamp with time zone, "decided_at" timestamp with time zone, "decision_note" text, "decided_by_id" uuid, "part_id" uuid);
INSERT INTO parts_partrevision VALUES
('07e0ce9aff184861ad607a7a2cbbc0b0'::uuid, 1, 'approved', 'Resistor 4k7', '', '', 3, '2026-12-24 22:59:19.988906+00:00'::timestamptz, '2026-12-24 22:59:20.032465+00:00'::timestamptz, '2026-12-24 22:59:20.041097+00:00'::timestamptz, '', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'ecde86cfcc4b48149e7a0f4f6788c4b6'::uuid),
('57b7b861a06c415fac2b75d4816f1b11'::uuid, 1, 'approved', 'Resistor 10k 5%', '', '', 3, '2026-12-24 22:59:20.408428+00:00'::timestamptz, '2026-12-24 22:59:20.435539+00:00'::timestamptz, '2026-12-24 22:59:20.445165+00:00'::timestamptz, '', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, '15b4834bd2184f238eaf2a5a53929873'::uuid),
('779f6652cdf14825b10c2a939a4c728f'::uuid, 1, 'draft', 'Resistor 1M', '', '', 1, '2026-12-24 22:59:20.594398+00:00'::timestamptz, NULL, NULL, '', NULL, '49f0871242074451977e9fea0e26b8fb'::uuid),
('8d4192b72b31413d81f4d4487e293302'::uuid, 1, 'draft', 'Resistor 100k', '', '', 3, '2026-12-24 22:59:20.260122+00:00'::timestamptz, '2026-12-24 22:59:20.308818+00:00'::timestamptz, '2026-12-24 22:59:20.318100+00:00'::timestamptz, 'Which power rating?', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'debfddabd7a947e188cf78b9b8db3699'::uuid),
('9142d140ae764675bba6ad3f814c7be7'::uuid, 2, 'in_review', 'Resistor 4k7 0.1%', '', 'Tighter tolerance', 3, '2026-12-24 22:59:20.105985+00:00'::timestamptz, '2026-12-24 22:59:20.169496+00:00'::timestamptz, NULL, '', NULL, 'ecde86cfcc4b48149e7a0f4f6788c4b6'::uuid),
('995143e7a96e440494e9d12ba1af8371'::uuid, 1, 'approved', 'Resistor 10k', '', '', 3, '2026-12-24 22:59:19.755433+00:00'::timestamptz, '2026-12-24 22:59:19.808126+00:00'::timestamptz, '2026-12-24 22:59:19.819238+00:00'::timestamptz, 'Looks good', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, '7e3feb901a5e49b588d9eb94df049ac9'::uuid),
('ab027c5ce86a45c1883d6bf4d31e5bd4'::uuid, 1, 'withdrawn', 'Resistor 0R', '', '', 2, '2026-12-24 22:59:20.333735+00:00'::timestamptz, NULL, NULL, 'Exists already', NULL, 'f941b9a2c8c34566add6f7db2c44cd16'::uuid),
('e3e3a5ff06fa45889b9ad8ebfa224e4c'::uuid, 1, 'approved', 'Header 4 pins', '', '', 3, '2026-12-24 22:59:20.636485+00:00'::timestamptz, '2026-12-24 22:59:20.659795+00:00'::timestamptz, '2026-12-24 22:59:20.668978+00:00'::timestamptz, '', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'dc66ac89f8b9406da6bab294f900312a'::uuid),
('e921fee3ffd14db1a14080bdba47b638'::uuid, 2, 'approved', 'Resistor 10k 1%', 'Rated at 70 °C', 'Tolerance was missing', 4, '2026-12-24 22:59:19.905599+00:00'::timestamptz, '2026-12-24 22:59:19.948254+00:00'::timestamptz, '2026-12-24 22:59:19.957901+00:00'::timestamptz, '', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, '7e3feb901a5e49b588d9eb94df049ac9'::uuid);

CREATE TABLE parts_partrevision_editors ("id" bigint, "partrevision_id" uuid, "user_id" uuid);
INSERT INTO parts_partrevision_editors VALUES
(1, '995143e7a96e440494e9d12ba1af8371'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(2, 'e921fee3ffd14db1a14080bdba47b638'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(4, '07e0ce9aff184861ad607a7a2cbbc0b0'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(5, '9142d140ae764675bba6ad3f814c7be7'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(7, '8d4192b72b31413d81f4d4487e293302'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(8, 'ab027c5ce86a45c1883d6bf4d31e5bd4'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(9, '57b7b861a06c415fac2b75d4816f1b11'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(10, '779f6652cdf14825b10c2a939a4c728f'::uuid, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid),
(11, 'e3e3a5ff06fa45889b9ad8ebfa224e4c'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid);

CREATE TABLE prices_provider ("code" character varying(30), "name" character varying(100), "enabled" boolean, "cache_hours" integer);
INSERT INTO prices_provider VALUES
('digikey', 'DigiKey', false, 12),
('farnell', 'Farnell', false, 0),
('mouser', 'Mouser', false, 0),
('nexar', 'Octopart', false, 24);

CREATE TABLE products_bomdownload ("id" uuid, "name" character varying(255), "at" timestamp with time zone, "by_id" uuid, "file_id" character varying(64), "revision_id" uuid);
INSERT INTO products_bomdownload VALUES
('90d778f70acf405fb557c3a75766686f'::uuid, 'Control board B BOM 2026-12-24.xlsx', '2026-12-24 22:59:21.120794+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '33f96ef89b7eba992463fc1faaadeaa676d62b3d07400c78402d306dade9f702', '75bae58eb8e745c0a9e1f517781419ff'::uuid);

CREATE TABLE products_bomline ("id" bigint, "kpn" character varying(60), "quantity" numeric(16,4), "designators" text, "description" character varying(300), "revision_id" uuid);
INSERT INTO products_bomline VALUES
(1, '1102-001', 2.0000, 'R1, R2', '', 'd987896d31514876b07702eb8cfff1a1'::uuid),
(2, '1301-004', 1.0000, 'X1', '', 'd987896d31514876b07702eb8cfff1a1'::uuid),
(3, '', 1.0000, 'TP1', '', 'd987896d31514876b07702eb8cfff1a1'::uuid),
(4, '1102-001', 3.0000, 'R1, R2, R3', '', '75bae58eb8e745c0a9e1f517781419ff'::uuid),
(5, '1301-004', 1.0000, 'X1', '', '75bae58eb8e745c0a9e1f517781419ff'::uuid),
(6, '', 1.0000, 'TP1', '', '75bae58eb8e745c0a9e1f517781419ff'::uuid),
(7, '1102-001', 2.0000, 'R1, R2', '', '7fbb2867074c44d0a850229ff9046fa0'::uuid),
(8, '1301-004', 1.0000, 'X1', '', '7fbb2867074c44d0a850229ff9046fa0'::uuid),
(9, '', 1.0000, 'TP1', '', '7fbb2867074c44d0a850229ff9046fa0'::uuid),
(10, '1102-001', 2.0000, 'R1, R2', '', '260aa68c144f493db5ba6169ada0f102'::uuid),
(11, '1301-004', 1.0000, 'X1', '', '260aa68c144f493db5ba6169ada0f102'::uuid),
(12, '', 1.0000, 'TP1', '', '260aa68c144f493db5ba6169ada0f102'::uuid),
(13, '1102-999', 1.0000, 'R9', '', '260aa68c144f493db5ba6169ada0f102'::uuid),
(14, '1102-001', 2.0000, 'R1, R2', '', '23fdea2bb3b1407ea1a0fb760551e97d'::uuid),
(15, '1301-004', 1.0000, 'X1', '', '23fdea2bb3b1407ea1a0fb760551e97d'::uuid),
(16, '', 1.0000, 'TP1', '', '23fdea2bb3b1407ea1a0fb760551e97d'::uuid);

CREATE TABLE products_pcb ("id" uuid, "name" character varying(80), "description" character varying(300), "repository_url" character varying(500), "version" integer, "picture_key" character varying(16));
INSERT INTO products_pcb VALUES
('e13770af6263461d93305562002b3268'::uuid, 'Power board', '', '', 1, ''),
('ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, 'Control board', 'Measures and controls', 'https://git.example.com/control', 1, '866fc87cf7c41795');

CREATE TABLE products_pcbfile ("id" uuid, "kind" character varying(20), "name" character varying(200), "file_id" character varying(64), "revision_id" uuid);
INSERT INTO products_pcbfile VALUES
('0524e08be41b4c2a9e54de20986c909c'::uuid, 'fabrication', 'gerber.zip', '98cb44193371cd372306aee401b2a64ade5035f49aba27acef1e636537a97947', '75bae58eb8e745c0a9e1f517781419ff'::uuid),
('333f87f37ecc42f3aff69141774f1ddb'::uuid, 'fabrication', 'gerber.zip', '05e8d7306b3a8130049cabf572ebccbd3e413e2f603fea08042a0e3186180a99', '7fbb2867074c44d0a850229ff9046fa0'::uuid),
('6df1c1799c434015b31b8ef4397462c7'::uuid, 'fabrication', 'gerber.zip', '05e8d7306b3a8130049cabf572ebccbd3e413e2f603fea08042a0e3186180a99', '260aa68c144f493db5ba6169ada0f102'::uuid),
('c4d69e9e677f41febbc0082e2e16234e'::uuid, 'fabrication', 'gerber.zip', '64ed3c0c7382687c511a1bf755f21f82cffb26291e345c177c82261feaf6a043', 'd987896d31514876b07702eb8cfff1a1'::uuid),
('e4c3839457e344a290e3178bae7e433a'::uuid, 'fabrication', 'gerber.zip', '64ed3c0c7382687c511a1bf755f21f82cffb26291e345c177c82261feaf6a043', '23fdea2bb3b1407ea1a0fb760551e97d'::uuid);

CREATE TABLE products_pcbpicture ("pcb_id" uuid, "content" bytea, "thumbnail" bytea);
INSERT INTO products_pcbpicture VALUES
('ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, '\x52494646bc0000005745425056503820b0000000f010009d012a2c01c8003e5128924723a2a1a1202800700a09696ee176b11edc07e0000013d807bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e14000feff80d3ffffe6095f906ed43ffffa30fe187f0c3fbc200000000000000000'::bytea, '\x524946466c0000005745425056503820600000005007009d012aa0006b003e5128924723a2a1a1208800700a09696ee17549701f8000013db622f105473db117882a39ed88bc4151cf6c45e20a8e7b622f105473dad00000feff01a7ffff304afc8376a1ffff461fc30fe187f784000000000000'::bytea);

CREATE TABLE products_pcbrevision ("id" uuid, "name" character varying(20), "notes" text, "repository_ref" character varying(100), "bom_name" character varying(200), "not_fitted" integer, "state" character varying(10), "version" integer, "created_at" timestamp with time zone, "released_at" timestamp with time zone, "bom_file_id" character varying(64), "pcb_id" uuid, "released_by_id" uuid);
INSERT INTO products_pcbrevision VALUES
('23fdea2bb3b1407ea1a0fb760551e97d'::uuid, 'A', '', '', 'A.csv', 0, 'draft', 3, '2026-12-24 22:59:21.143228+00:00'::timestamptz, NULL, '9201a3934727dff414386d72a3411e89379b2145ac51e6ff60ff98188421045b', 'e13770af6263461d93305562002b3268'::uuid, NULL),
('260aa68c144f493db5ba6169ada0f102'::uuid, 'C', 'Quieter', '', 'C.csv', 0, 'waiting', 4, '2026-12-24 22:59:21.001492+00:00'::timestamptz, NULL, 'f797ad31befd8c35429614c843d5fe5926bb40d7946a25b89784f699ebb77885', 'ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, NULL),
('75bae58eb8e745c0a9e1f517781419ff'::uuid, 'B', 'More filtering', '', 'B.csv', 0, 'released', 5, '2026-12-24 22:59:20.847368+00:00'::timestamptz, '2026-12-24 22:59:20.922288+00:00'::timestamptz, '44b8ae51bc69fb5c7395461b7bcab1839cec8e109eed3823c20b993443147bed', 'ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, 'be367adfafed4105bd9fcc0f8eee1688'::uuid),
('7fbb2867074c44d0a850229ff9046fa0'::uuid, 'C', '', '', 'C.csv', 0, 'discarded', 4, '2026-12-24 22:59:20.935950+00:00'::timestamptz, NULL, '9201a3934727dff414386d72a3411e89379b2145ac51e6ff60ff98188421045b', 'ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, NULL),
('d987896d31514876b07702eb8cfff1a1'::uuid, 'A', 'First series', 'v1', 'A.csv', 0, 'released', 4, '2026-12-24 22:59:20.733794+00:00'::timestamptz, '2026-12-24 22:59:20.821406+00:00'::timestamptz, '9201a3934727dff414386d72a3411e89379b2145ac51e6ff60ff98188421045b', 'ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, 'be367adfafed4105bd9fcc0f8eee1688'::uuid);

CREATE TABLE products_pcbrevision_editors ("id" bigint, "pcbrevision_id" uuid, "user_id" uuid);
INSERT INTO products_pcbrevision_editors VALUES
(1, 'd987896d31514876b07702eb8cfff1a1'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(4, '75bae58eb8e745c0a9e1f517781419ff'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(7, '7fbb2867074c44d0a850229ff9046fa0'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(10, '260aa68c144f493db5ba6169ada0f102'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(13, '23fdea2bb3b1407ea1a0fb760551e97d'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid);

CREATE TABLE products_product ("id" uuid, "name" character varying(80), "description" character varying(300), "version" integer, "picture_key" character varying(16), "lifecycle" character varying(12));
INSERT INTO products_product VALUES
('2371cc4a747647948b2766b7732e7907'::uuid, 'MV 10', 'Drive 10 kW', 1, 'a5cbc1e75cec2032', 'active'),
('37f4b36f8de648afba5c8e538499c05b'::uuid, 'LV 1', '', 1, '', 'discontinued');

CREATE TABLE products_product_tags ("id" bigint, "product_id" uuid, "tag_id" uuid);
INSERT INTO products_product_tags VALUES
(1, '2371cc4a747647948b2766b7732e7907'::uuid, '6a3982262c194757947ec8ce495cfcf1'::uuid),
(2, '2371cc4a747647948b2766b7732e7907'::uuid, '55210368a0d34910bcaed3ce5f27fd99'::uuid),
(3, '37f4b36f8de648afba5c8e538499c05b'::uuid, '6a3982262c194757947ec8ce495cfcf1'::uuid);

CREATE TABLE products_productpart ("id" uuid, "quantity" numeric(10,4), "part_id" uuid, "product_id" uuid);
INSERT INTO products_productpart VALUES
('52874c6531814754aedd682998257c09'::uuid, 1.5000, '7e3feb901a5e49b588d9eb94df049ac9'::uuid, '2371cc4a747647948b2766b7732e7907'::uuid);

CREATE TABLE products_productpcb ("id" uuid, "quantity" smallint, "pcb_id" uuid, "product_id" uuid);
INSERT INTO products_productpcb VALUES
('0803e82c01ea4013b8e1a774b460f056'::uuid, 1, 'ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, '2371cc4a747647948b2766b7732e7907'::uuid),
('9526969bb74f49aa887710f668e20f89'::uuid, 1, 'ed4acf3172a84ea3beb13d201a9f2e6e'::uuid, '37f4b36f8de648afba5c8e538499c05b'::uuid),
('a2f49b7151eb47beb4b41c722c380cf0'::uuid, 1, 'e13770af6263461d93305562002b3268'::uuid, '2371cc4a747647948b2766b7732e7907'::uuid);

CREATE TABLE products_productpicture ("product_id" uuid, "content" bytea, "thumbnail" bytea);
INSERT INTO products_productpicture VALUES
('2371cc4a747647948b2766b7732e7907'::uuid, '\x52494646bc0000005745425056503820b0000000b010009d012a2c01c8003e5128924723a2a1a1202800700a09696ee176b11edc0000159bb5e2e4e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed9390f7db2721efb64e43df6c9c87bed938fe000feffce541ffffd0a1ffe850fff4287ff4287ffee832ce19cc00000000000000000'::bytea, '\x524946466c0000005745425056503820600000001007009d012aa0006b003e5128924723a2a1a1208800700a09696ee1754970000159d88bc4151cf6c45e20a8e7b622f105473db117882a39ed88bc4151cf6c2e0000feff9ca83fffe850fff4287ffa143ffa143ffe851b2897cc000000000000'::bytea);

CREATE TABLE products_tag ("id" uuid, "name" character varying(80));
INSERT INTO products_tag VALUES
('55210368a0d34910bcaed3ce5f27fd99'::uuid, 'Medium voltage'),
('6a3982262c194757947ec8ce495cfcf1'::uuid, 'Drives');

CREATE TABLE reviews_comment ("id" uuid, "at" timestamp with time zone, "text" text, "author_id" uuid, "part_revision_id" uuid, "pcb_revision_id" uuid, "source_id" uuid, "manufacturer_part_id" uuid);
INSERT INTO reviews_comment VALUES
('0134114ecaed43b38a840baa5d5d79ed'::uuid, '2026-12-24 22:59:19.642107+00:00'::timestamptz, 'We used it before.', '92f904f87a6046e1a0489e72a9053883'::uuid, NULL, NULL, NULL, 'b3f1544a7c2c415189bec23b412516d6'::uuid),
('30f186378c8b4d518cfeb19ac98f19cb'::uuid, '2026-12-24 22:59:19.629668+00:00'::timestamptz, 'Second source for the 4k7', '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL, NULL, NULL, 'b3f1544a7c2c415189bec23b412516d6'::uuid),
('76d3b86a92a34d91bf3311366dbf022c'::uuid, '2026-12-24 22:59:20.237302+00:00'::timestamptz, 'Is 0.1% available in 0603?', '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, '9142d140ae764675bba6ad3f814c7be7'::uuid, NULL, NULL, NULL),
('e44dd83441b343af9d9ab0371ec7a543'::uuid, '2026-12-24 22:59:21.077034+00:00'::timestamptz, 'Please check the filter', '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL, '260aa68c144f493db5ba6169ada0f102'::uuid, NULL, NULL);

CREATE TABLE reviews_reviewer ("id" uuid, "assigned_at" timestamp with time zone, "done_version" integer, "done_at" timestamp with time zone, "assigned_by_id" uuid, "part_revision_id" uuid, "pcb_revision_id" uuid, "source_id" uuid, "user_id" uuid, "manufacturer_part_id" uuid);
INSERT INTO reviews_reviewer VALUES
('416ce71c21174e0f9ddb032eaacff488'::uuid, '2026-12-24 22:59:20.181270+00:00'::timestamptz, NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '9142d140ae764675bba6ad3f814c7be7'::uuid, NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, NULL),
('b158db0669444920ae12b74c01e8b16b'::uuid, '2026-12-24 22:59:21.065084+00:00'::timestamptz, NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL, '260aa68c144f493db5ba6169ada0f102'::uuid, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, NULL),
('f573ba8bea1f4704b01e9fced280e341'::uuid, '2026-12-24 22:59:20.222923+00:00'::timestamptz, NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '9142d140ae764675bba6ad3f814c7be7'::uuid, NULL, NULL, '3ebd7d69569a46f3a2b3844c9cfff681'::uuid, NULL),
('f85095f018e24045a8dc984170222afa'::uuid, '2026-12-24 22:59:19.615464+00:00'::timestamptz, NULL, NULL, '16270cbadf914c459266e4b9ca4f4b80'::uuid, NULL, NULL, NULL, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'b3f1544a7c2c415189bec23b412516d6'::uuid);

CREATE TABLE socialaccount_socialaccount ("id" integer, "provider" character varying(200), "uid" character varying(191), "last_login" timestamp with time zone, "date_joined" timestamp with time zone, "extra_data" jsonb, "user_id" uuid);
INSERT INTO socialaccount_socialaccount VALUES
(1, 'sso', 'uid-ada', '2026-12-24 22:59:19.187603+00:00'::timestamptz, '2026-12-24 22:59:19.187614+00:00'::timestamptz, '{"sub": "uid-ada"}'::jsonb, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(2, 'sso', 'uid-ben', '2026-12-24 22:59:19.195167+00:00'::timestamptz, '2026-12-24 22:59:19.195177+00:00'::timestamptz, '{"sub": "uid-ben"}'::jsonb, 'be367adfafed4105bd9fcc0f8eee1688'::uuid),
(3, 'sso', 'uid-cora', '2026-12-24 22:59:19.202344+00:00'::timestamptz, '2026-12-24 22:59:19.202354+00:00'::timestamptz, '{"sub": "uid-cora"}'::jsonb, '92f904f87a6046e1a0489e72a9053883'::uuid),
(4, 'sso', 'uid-dan', '2026-12-24 22:59:19.205743+00:00'::timestamptz, '2026-12-24 22:59:19.205750+00:00'::timestamptz, '{"sub": "uid-dan"}'::jsonb, '291adf54e83f4e2eacd496570403ec45'::uuid);

CREATE TABLE sources_approvedsource ("id" uuid, "state" character varying(10), "restriction" character varying(300), "proposed_at" timestamp with time zone, "decided_at" timestamp with time zone, "decision_note" character varying(300), "decided_by_id" uuid, "part_id" uuid, "proposed_by_id" uuid, "manufacturer_part_id" uuid, "reason" character varying(300));
INSERT INTO sources_approvedsource VALUES
('0dcfe3fb92734e499b66387febd670de'::uuid, 'removed', '', '2026-12-24 22:59:20.018161+00:00'::timestamptz, '2026-12-24 22:59:20.076299+00:00'::timestamptz, 'Too expensive', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'ecde86cfcc4b48149e7a0f4f6788c4b6'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'c28512eb75994f04bacdc672ddc4cf1a'::uuid, ''),
('14310476b7f74d46af4b990c78940d58'::uuid, 'removed', '', '2026-12-24 22:59:20.515433+00:00'::timestamptz, '2026-12-24 22:59:20.526148+00:00'::timestamptz, 'Proposed by mistake', '16270cbadf914c459266e4b9ca4f4b80'::uuid, '15b4834bd2184f238eaf2a5a53929873'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '8a6ae6d832b1427dbe72e58d69ecd125'::uuid, ''),
('272d9966fa6745d9a592c6a07aa119a1'::uuid, 'proposed', '', '2026-12-24 22:59:20.158117+00:00'::timestamptz, NULL, '', NULL, 'ecde86cfcc4b48149e7a0f4f6788c4b6'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'eb9dfbade7b64664aae0f878bcc53747'::uuid, ''),
('27f9a1e140924ff486e28fdb3471db54'::uuid, 'proposed', '', '2026-12-24 22:59:20.295306+00:00'::timestamptz, NULL, '', NULL, 'debfddabd7a947e188cf78b9b8db3699'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'eb9dfbade7b64664aae0f878bcc53747'::uuid, 'Same series'),
('53458c24f8664b26a4963e0d6926c3bd'::uuid, 'removed', '', '2026-12-24 22:59:20.364716+00:00'::timestamptz, '2026-12-24 22:59:20.384085+00:00'::timestamptz, 'Exists already', '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'f941b9a2c8c34566add6f7db2c44cd16'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'c28512eb75994f04bacdc672ddc4cf1a'::uuid, ''),
('69d666a3b87340899d16098835cc1572'::uuid, 'rejected', '', '2026-12-24 22:59:20.475339+00:00'::timestamptz, '2026-12-24 22:59:20.489496+00:00'::timestamptz, 'Wrong value', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, '15b4834bd2184f238eaf2a5a53929873'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'c28512eb75994f04bacdc672ddc4cf1a'::uuid, ''),
('a0e87882e93e4da1b9c18a4f4f8c6b80'::uuid, 'proposed', '', '2026-12-24 22:59:20.694933+00:00'::timestamptz, NULL, '', NULL, 'dc66ac89f8b9406da6bab294f900312a'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '5b05ee69051f4a89ae0ff4c2b71ca4e2'::uuid, ''),
('adc7e3c2cd46410ea3e3c498b988553c'::uuid, 'approved', '', '2026-12-24 22:59:19.791124+00:00'::timestamptz, '2026-12-24 22:59:19.836347+00:00'::timestamptz, 'Together with revision 1', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, '7e3feb901a5e49b588d9eb94df049ac9'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'eb9dfbade7b64664aae0f878bcc53747'::uuid, 'Standard part'),
('c742d72b66674c248c3e2c599411d35f'::uuid, 'approved', 'Only for prototypes', '2026-12-24 22:59:19.867939+00:00'::timestamptz, '2026-12-24 22:59:19.881598+00:00'::timestamptz, 'Second source', 'be367adfafed4105bd9fcc0f8eee1688'::uuid, '7e3feb901a5e49b588d9eb94df049ac9'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '8a6ae6d832b1427dbe72e58d69ecd125'::uuid, '');

CREATE TABLE sources_manufacturer ("id" uuid, "name" character varying(150));
INSERT INTO sources_manufacturer VALUES
('30ff366a20fb46d1b598ba26c2bfe85d'::uuid, 'Yageo'),
('9b721b67d9c84907bc8694f2f94f9857'::uuid, 'Panasonic'),
('c9a61d888d014f8fa9acbb6481e7340a'::uuid, 'Example Magnetics'),
('fdbbe46e9fa04f4e8f77b8cefab3c296'::uuid, 'Vishay');

CREATE TABLE sources_manufacturername ("id" uuid, "name" character varying(150), "key" character varying(150), "manufacturer_id" uuid);
INSERT INTO sources_manufacturername VALUES
('04748bd6cea94358b26333b67fbd9f66'::uuid, 'Panasonic', 'panasonic', '9b721b67d9c84907bc8694f2f94f9857'::uuid),
('0f4782c799914db49793a65b8dfa04e3'::uuid, 'Example Magnetics', 'examplemagnetics', 'c9a61d888d014f8fa9acbb6481e7340a'::uuid),
('254c270d39ef4b319772787bf019b87d'::uuid, 'Vishay Dale', 'vishaydale', 'fdbbe46e9fa04f4e8f77b8cefab3c296'::uuid),
('c892b1553bf9409d997ca5f5f10ec083'::uuid, 'Yageo', 'yageo', '30ff366a20fb46d1b598ba26c2bfe85d'::uuid),
('d557620b0d374dcb87bba92ffb3dd169'::uuid, 'Vishay', 'vishay', 'fdbbe46e9fa04f4e8f77b8cefab3c296'::uuid);

CREATE TABLE sources_manufacturerpart ("id" uuid, "mpn" character varying(100), "key" character varying(100), "description" character varying(200), "datasheet_url" character varying(500), "notes" text, "status" character varying(12), "last_buy_date" date, "checked_at" timestamp with time zone, "version" integer, "created_at" timestamp with time zone, "created_by_id" uuid, "manufacturer_id" uuid, "rohs" character varying(15), "decided_at" timestamp with time zone, "decided_by_id" uuid, "state" character varying(10), "submitted_at" timestamp with time zone, "custom_made" boolean);
INSERT INTO sources_manufacturerpart VALUES
('10a32cb4aa7046a4877607803b2069d9'::uuid, 'ERJ-RETURNED', 'erjreturned', '', '', '', 'unknown', NULL, NULL, 3, '2026-12-24 22:59:19.702913+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '9b721b67d9c84907bc8694f2f94f9857'::uuid, 'unknown', NULL, NULL, 'draft', '2026-12-24 22:59:19.709348+00:00'::timestamptz, false),
('31e264bda8eb4098800f53648600e6d8'::uuid, 'ERJ-WRONG', 'erjwrong', '', '', '', 'unknown', NULL, NULL, 2, '2026-12-24 22:59:19.650900+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '9b721b67d9c84907bc8694f2f94f9857'::uuid, 'unknown', NULL, NULL, 'discarded', NULL, false),
('5b05ee69051f4a89ae0ff4c2b71ca4e2'::uuid, 'T-100', 't100', '', '', 'Drawing 4711', 'unknown', NULL, NULL, 3, '2026-12-24 22:59:19.544022+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'c9a61d888d014f8fa9acbb6481e7340a'::uuid, 'unknown', '2026-12-24 22:59:19.558244+00:00'::timestamptz, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'approved', '2026-12-24 22:59:19.549946+00:00'::timestamptz, true),
('6a2944c3eae74128ae4d5dc9a6d53cff'::uuid, 'ERJ-BACK', 'erjback', '', '', '', 'unknown', NULL, NULL, 3, '2026-12-24 22:59:19.672706+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '9b721b67d9c84907bc8694f2f94f9857'::uuid, 'unknown', NULL, NULL, 'draft', NULL, false),
('8a6ae6d832b1427dbe72e58d69ecd125'::uuid, 'RC0603-10K', 'rc060310k', 'Chip resistor', '', '', 'last_buy', '2027-06-30'::date, '2026-12-24 22:59:19.486735+00:00'::timestamptz, 3, '2026-12-24 22:59:19.461728+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '30ff366a20fb46d1b598ba26c2bfe85d'::uuid, 'unknown', '2026-12-24 22:59:19.475855+00:00'::timestamptz, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'approved', '2026-12-24 22:59:19.467764+00:00'::timestamptz, false),
('b3f1544a7c2c415189bec23b412516d6'::uuid, 'ERJ-3EKF4701V', 'erj3ekf4701v', '', '', '', 'unknown', NULL, NULL, 2, '2026-12-24 22:59:19.595718+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '9b721b67d9c84907bc8694f2f94f9857'::uuid, 'unknown', NULL, NULL, 'waiting', '2026-12-24 22:59:19.601472+00:00'::timestamptz, false),
('c28512eb75994f04bacdc672ddc4cf1a'::uuid, 'CRCW0603-4K7', 'crcw06034k7', '', '', '', 'unknown', NULL, NULL, 3, '2026-12-24 22:59:19.499974+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'fdbbe46e9fa04f4e8f77b8cefab3c296'::uuid, 'unknown', '2026-12-24 22:59:19.516796+00:00'::timestamptz, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'approved', '2026-12-24 22:59:19.508103+00:00'::timestamptz, false),
('d7a3893bdf974f8e866b78ffdd15c78a'::uuid, 'ERJ-3EKF1002V', 'erj3ekf1002v', '', '', '', 'unknown', NULL, NULL, 1, '2026-12-24 22:59:19.582578+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '9b721b67d9c84907bc8694f2f94f9857'::uuid, 'unknown', NULL, NULL, 'draft', NULL, false),
('eb9dfbade7b64664aae0f878bcc53747'::uuid, 'CRCW0603-10K', 'crcw060310k', 'Chip resistor', 'https://example.com/crcw.pdf', '', 'active', NULL, '2026-12-24 22:59:19.437008+00:00'::timestamptz, 3, '2026-12-24 22:59:19.401265+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'fdbbe46e9fa04f4e8f77b8cefab3c296'::uuid, 'compliant', '2026-12-24 22:59:19.421453+00:00'::timestamptz, 'be367adfafed4105bd9fcc0f8eee1688'::uuid, 'approved', '2026-12-24 22:59:19.410681+00:00'::timestamptz, false);

CREATE TABLE sources_manufacturerpart_editors ("id" bigint, "manufacturerpart_id" uuid, "user_id" uuid);
INSERT INTO sources_manufacturerpart_editors VALUES
(1, 'eb9dfbade7b64664aae0f878bcc53747'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(2, '8a6ae6d832b1427dbe72e58d69ecd125'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(3, 'c28512eb75994f04bacdc672ddc4cf1a'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(4, '5b05ee69051f4a89ae0ff4c2b71ca4e2'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(5, 'd7a3893bdf974f8e866b78ffdd15c78a'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(6, 'b3f1544a7c2c415189bec23b412516d6'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(7, '31e264bda8eb4098800f53648600e6d8'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(8, '6a2944c3eae74128ae4d5dc9a6d53cff'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid),
(9, '10a32cb4aa7046a4877607803b2069d9'::uuid, '16270cbadf914c459266e4b9ca4f4b80'::uuid);

CREATE TABLE sources_statusrecord ("id" uuid, "status" character varying(12), "last_buy_date" date, "source" character varying(300), "at" timestamp with time zone, "by_id" uuid, "manufacturer_part_id" uuid);
INSERT INTO sources_statusrecord VALUES
('a20de353b6544804ab692d41cbad2bf0'::uuid, 'last_buy', '2027-06-30'::date, 'PCN 2026-14', '2026-12-24 22:59:19.486735+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, '8a6ae6d832b1427dbe72e58d69ecd125'::uuid),
('f2d5256b956c48cc9ba2b7a485d47b8e'::uuid, 'active', NULL, 'https://example.com/status', '2026-12-24 22:59:19.437008+00:00'::timestamptz, '16270cbadf914c459266e4b9ca4f4b80'::uuid, 'eb9dfbade7b64664aae0f878bcc53747'::uuid);
