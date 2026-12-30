-- REMOVE SECTION --
DROP TABLE option_t CASCADE;
DROP TABLE poll_candidate_t CASCADE;
DROP TABLE poll_candidate_list_t CASCADE;
DROP TABLE vote_t CASCADE;
ALTER TABLE group_t DROP COLUMN used_as_motion_poll_default_id CASCADE;
ALTER TABLE group_t DROP COLUMN used_as_assignment_poll_default_id CASCADE;
ALTER TABLE group_t DROP COLUMN used_as_topic_poll_default_id CASCADE;
ALTER TABLE group_t DROP COLUMN used_as_poll_default_id CASCADE;
ALTER TABLE meeting_t DROP COLUMN motion_poll_ballot_paper_selection CASCADE;
ALTER TABLE meeting_t DROP COLUMN motion_poll_ballot_paper_number CASCADE;
ALTER TABLE meeting_t DROP COLUMN motion_poll_default_type CASCADE;
ALTER TABLE meeting_t DROP COLUMN motion_poll_default_method CASCADE;
ALTER TABLE meeting_t DROP COLUMN motion_poll_default_onehundred_percent_base CASCADE;
ALTER TABLE meeting_t DROP COLUMN motion_poll_default_backend CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_ballot_paper_selection CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_ballot_paper_number CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_enable_max_votes_per_option CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_sort_poll_result_by_votes CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_default_type CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_default_method CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_default_onehundred_percent_base CASCADE;
ALTER TABLE meeting_t DROP COLUMN assignment_poll_default_backend CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_ballot_paper_selection CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_ballot_paper_number CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_sort_poll_result_by_votes CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_default_type CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_default_method CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_default_onehundred_percent_base CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_default_backend CASCADE;
ALTER TABLE meeting_t DROP COLUMN poll_default_live_voting_enabled CASCADE;
ALTER TABLE meeting_user_t DROP COLUMN vote_delegated_to_id CASCADE;
ALTER TABLE poll_t DROP COLUMN description CASCADE;
ALTER TABLE poll_t DROP COLUMN type CASCADE;
DROP TYPE enum_poll_type;
ALTER TABLE poll_t DROP COLUMN backend CASCADE;
ALTER TABLE poll_t DROP COLUMN pollmethod CASCADE;
DROP TYPE enum_poll_pollmethod;
ALTER TABLE poll_t DROP COLUMN min_votes_amount CASCADE;
ALTER TABLE poll_t DROP COLUMN max_votes_amount CASCADE;
ALTER TABLE poll_t DROP COLUMN max_votes_per_option CASCADE;
ALTER TABLE poll_t DROP COLUMN global_yes CASCADE;
ALTER TABLE poll_t DROP COLUMN global_no CASCADE;
ALTER TABLE poll_t DROP COLUMN global_abstain CASCADE;
ALTER TABLE poll_t DROP COLUMN onehundred_percent_base CASCADE;
ALTER TABLE poll_t DROP COLUMN votesvalid CASCADE;
ALTER TABLE poll_t DROP COLUMN votesinvalid CASCADE;
ALTER TABLE poll_t DROP COLUMN votescast CASCADE;
ALTER TABLE poll_t DROP COLUMN entitled_users_at_stop CASCADE;
ALTER TABLE poll_t DROP COLUMN global_option_id CASCADE;
DROP TABLE nm_poll_voted_ids_user_t CASCADE;
DROP TRIGGER equal_meeting_id_on_meeting_user_vote_delegations_from_ids ON meeting_user_t;
DROP TRIGGER equal_meeting_id_on_motion_option_ids ON motion_t;
DROP TRIGGER equal_meeting_id_on_poll_option_ids ON poll_t;
DROP TYPE enum_ballot_paper_selection;
DROP TYPE enum_poll_backends;
DROP TYPE enum_onehundred_percent_bases;

-- RENAME SECTION --
ALTER TYPE enum_group_permissions RENAME VALUE 'poll.can_manage' TO 'agenda_item.can_manage_polls';
ALTER TYPE enum_group_permissions ADD VALUE 'agenda_item.can_see_polls' AFTER 'agenda_item.can_manage_polls';
ALTER TYPE enum_group_permissions ADD VALUE 'assignment.can_see_polls' AFTER 'assignment.can_nominate_self';
ALTER TYPE enum_group_permissions ADD VALUE 'motion.can_see_polls' AFTER 'motion.can_manage_polls';
ALTER TYPE enum_meeting_motion_poll_projection_name_order_first RENAME TO enum_meeting_poll_projection_name_order_first;
ALTER TABLE meeting_t RENAME COLUMN motion_poll_projection_name_order_first TO poll_projection_name_order_first;
ALTER TABLE meeting_t RENAME COLUMN motion_poll_projection_max_columns TO poll_projection_max_columns;
ALTER TABLE poll_t RENAME COLUMN is_pseudoanonymized TO anonymized;
ALTER TABLE poll_t ALTER COLUMN anonymized SET DEFAULT False;
DROP VIEW "projector";
ALTER TABLE projector_t RENAME COLUMN used_as_default_projector_for_poll_in_meeting_id TO used_as_default_projector_for_topic_poll_in_meeting_id;
ALTER INDEX idx_projector_t_used_as_default_projector_for_poll_in_me446bdba RENAME TO idx_projector_t_used_as_default_projector_for_topic_pollb4f5002;
ALTER TABLE projector_t RENAME CONSTRAINT fk_projector_t_used_as_default_projector_for_poll_in_mee417a148 TO fk_projector_t_used_as_default_projector_for_topic_poll_b2f5888;
DROP TRIGGER tr_log_projector_used_as_default_projector_for_poll_in_m4a22220 ON projector_t;
DROP TRIGGER tr_i_not_null_meeting_default_projector_poll_ids ON meeting_t;
DROP TRIGGER tr_ud_not_null_meeting_default_projector_poll_ids ON projector_t;

CREATE CONSTRAINT TRIGGER tr_i_not_null_meeting_default_projector_topic_poll_ids AFTER INSERT ON meeting_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_n('meeting_t', 'default_projector_topic_poll_ids', 'projector_t', 'used_as_default_projector_for_topic_poll_in_meeting_id');

CREATE CONSTRAINT TRIGGER tr_ud_not_null_meeting_default_projector_topic_poll_ids AFTER UPDATE OF used_as_default_projector_for_topic_poll_in_meeting_id OR DELETE ON projector_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_n('meeting_t', 'default_projector_topic_poll_ids', 'projector_t', 'used_as_default_projector_for_topic_poll_in_meeting_id');

CREATE TRIGGER tr_log_projector_used_as_default_projector_for_topic_polbd5c6c8 AFTER INSERT OR UPDATE OF used_as_default_projector_for_topic_poll_in_meeting_id OR DELETE ON projector_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting', 'used_as_default_projector_for_topic_poll_in_meeting_id', 'default_projector_topic_poll_ids');

-- ADD SECTION --
CREATE TYPE enum_required_majority AS ENUM ('no_majority', 'two_third_majority', 'absolute_majority');

CREATE TYPE enum_required_majority_selection AS ENUM ('no_majority', 'two_third_majority', 'absolute_majority', 'simple_majority');

CREATE TYPE enum_poll_visibility AS ENUM ('manually', 'named', 'open', 'secret');

CREATE TYPE enum_meeting_poll_setting_method AS ENUM ('approval.yes_no', 'approval.yes_no_abstain', 'selection.yes', 'selection.no', 'rating_score', 'rating_approval.yes_no', 'rating_approval.yes_no_abstain');


CREATE TABLE meeting_poll_setting_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    sort_result_by_votes boolean
        CONSTRAINT default_meeting_poll_setting_sort_result_by_votes DEFAULT True,
    allow_live_voting boolean
        CONSTRAINT default_meeting_poll_setting_allow_live_voting DEFAULT False,
    enable_majorities boolean
        CONSTRAINT default_meeting_poll_setting_enable_majorities DEFAULT True,
    enable_max_yes_votes boolean
        CONSTRAINT default_meeting_poll_setting_enable_max_yes_votes DEFAULT False,
    enable_cumulative_voting boolean
        CONSTRAINT default_meeting_poll_setting_enable_cumulative_voting DEFAULT False,
    enable_max_options_limit boolean
        CONSTRAINT default_meeting_poll_setting_enable_max_options_limit DEFAULT False,
    method enum_meeting_poll_setting_method,
    visibility enum_poll_visibility
        CONSTRAINT default_meeting_poll_setting_visibility DEFAULT 'secret',
    enable_live_voting boolean
        CONSTRAINT default_meeting_poll_setting_enable_live_voting DEFAULT False,
    required_majority varchar(256)
        CONSTRAINT default_meeting_poll_setting_required_majority DEFAULT 'no_majority',
    onehundred_percent_base varchar(256)
        CONSTRAINT default_meeting_poll_setting_onehundred_percent_base DEFAULT 'valid',
    meeting_id integer
        CONSTRAINT required_meeting_poll_setting_meeting_id NOT NULL
);




CREATE TABLE poll_ballot_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    weight decimal(16,6)
        CONSTRAINT default_poll_ballot_weight DEFAULT '1.000000',
    split boolean
        CONSTRAINT default_poll_ballot_split DEFAULT False,
    value text,
    poll_id integer
        CONSTRAINT required_poll_ballot_poll_id NOT NULL,
    poll_ballot_user_id integer
        CONSTRAINT unique_poll_ballot_poll_ballot_user_id UNIQUE DEFERRABLE
);




CREATE TABLE poll_ballot_user_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    poll_id integer
        CONSTRAINT required_poll_ballot_user_poll_id NOT NULL,
    acting_meeting_user_id integer,
    represented_meeting_user_id integer,
    CONSTRAINT unique_poll_ballot_user_poll_id_represented_meeting_user_id UNIQUE (poll_id, represented_meeting_user_id) DEFERRABLE
);



CREATE TYPE enum_poll_config_approval_onehundred_percent_base AS ENUM ('yes_no', 'yes_no_abstain', 'valid', 'cast', 'entitled', 'entitled_present', 'disabled');


CREATE TABLE poll_config_approval_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    allow_abstain boolean
        CONSTRAINT default_poll_config_approval_allow_abstain DEFAULT True,
    onehundred_percent_base enum_poll_config_approval_onehundred_percent_base
        CONSTRAINT required_poll_config_approval_onehundred_percent_base NOT NULL,
    required_majority enum_required_majority
        CONSTRAINT default_poll_config_approval_required_majority DEFAULT 'no_majority'
);



CREATE TYPE enum_poll_config_rating_approval_onehundred_percent_base AS ENUM ('yes_no', 'yes_no_abstain', 'valid', 'cast', 'entitled', 'entitled_present', 'disabled');


CREATE TABLE poll_config_rating_approval_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    max_options_amount integer
        CONSTRAINT default_poll_config_rating_approval_max_options_amount DEFAULT 0,
    min_options_amount integer
        CONSTRAINT default_poll_config_rating_approval_min_options_amount DEFAULT 0,
    max_yes_amount integer,
    allow_abstain boolean
        CONSTRAINT default_poll_config_rating_approval_allow_abstain DEFAULT True,
    onehundred_percent_base enum_poll_config_rating_approval_onehundred_percent_base
        CONSTRAINT required_poll_config_rating_approval_onehundred_percent_base NOT NULL,
    required_majority enum_required_majority
        CONSTRAINT default_poll_config_rating_approval_required_majority DEFAULT 'no_majority'
);



CREATE TYPE enum_poll_config_rating_score_onehundred_percent_base AS ENUM ('no_general', 'valid', 'cast', 'entitled', 'entitled_present', 'disabled');


CREATE TABLE poll_config_rating_score_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    max_options_amount integer
        CONSTRAINT default_poll_config_rating_score_max_options_amount DEFAULT 0,
    min_options_amount integer
        CONSTRAINT default_poll_config_rating_score_min_options_amount DEFAULT 0,
    max_votes_per_option integer
        CONSTRAINT default_poll_config_rating_score_max_votes_per_option DEFAULT 0,
    max_vote_sum integer
        CONSTRAINT default_poll_config_rating_score_max_vote_sum DEFAULT 0,
    min_vote_sum integer
        CONSTRAINT default_poll_config_rating_score_min_vote_sum DEFAULT 0,
    onehundred_percent_base enum_poll_config_rating_score_onehundred_percent_base
        CONSTRAINT required_poll_config_rating_score_onehundred_percent_base NOT NULL,
    required_majority enum_required_majority_selection
        CONSTRAINT default_poll_config_rating_score_required_majority DEFAULT 'no_majority'
);



CREATE TYPE enum_poll_config_selection_onehundred_percent_base AS ENUM ('no_general', 'no_nota', 'no_empty', 'valid', 'cast', 'entitled', 'entitled_present', 'disabled');


CREATE TABLE poll_config_selection_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    max_options_amount integer
        CONSTRAINT default_poll_config_selection_max_options_amount DEFAULT 0,
    min_options_amount integer
        CONSTRAINT default_poll_config_selection_min_options_amount DEFAULT 0,
    allow_nota boolean
        CONSTRAINT default_poll_config_selection_allow_nota DEFAULT False,
    strike_out boolean
        CONSTRAINT default_poll_config_selection_strike_out DEFAULT False,
    onehundred_percent_base enum_poll_config_selection_onehundred_percent_base
        CONSTRAINT required_poll_config_selection_onehundred_percent_base NOT NULL,
    required_majority enum_required_majority_selection
        CONSTRAINT default_poll_config_selection_required_majority DEFAULT 'no_majority',
    display_chart varchar(256)
);




CREATE TABLE poll_config_stv_scottish_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    posts integer
        CONSTRAINT minimum_poll_config_stv_scottish_posts CHECK (posts >= 1)
        CONSTRAINT default_poll_config_stv_scottish_posts DEFAULT 1
);




CREATE TABLE poll_entitled_user_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    poll_id integer
        CONSTRAINT required_poll_entitled_user_poll_id NOT NULL,
    meeting_user_id integer,
    delegated_meeting_user_id integer,
    present boolean
        CONSTRAINT required_poll_entitled_user_present NOT NULL,
    original_user_id integer,
    original_delegated_user_id integer,
    CONSTRAINT unique_poll_entitled_user_poll_id_meeting_user_id_origin21e2c2f UNIQUE (poll_id, meeting_user_id, original_user_id) DEFERRABLE
);




CREATE TABLE poll_option_t (
    id integer PRIMARY KEY GENERATED BY DEFAULT AS IDENTITY NOT NULL,
    poll_id integer
        CONSTRAINT required_poll_option_poll_id NOT NULL,
    weight integer,
    text varchar(256),
    content_object_id varchar(100),
    content_object_id_meeting_user_id integer
        CONSTRAINT generated_always_as_poll_option_content_object_id_meetinab51685 GENERATED ALWAYS AS (CASE WHEN split_part(content_object_id, '/', 1) = 'meeting_user' THEN cast(split_part(content_object_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    content_object_id_user_id integer
        CONSTRAINT generated_always_as_poll_option_content_object_id_user_id GENERATED ALWAYS AS (CASE WHEN split_part(content_object_id, '/', 1) = 'user' THEN cast(split_part(content_object_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    CONSTRAINT valid_poll_option_content_object_id_part1 CHECK (split_part(content_object_id, '/', 1) IN ('meeting_user','user'))
);



ALTER TABLE meeting_t
    ADD COLUMN users_vote_delegations_max_amount integer
        CONSTRAINT default_meeting_users_vote_delegations_max_amount DEFAULT 1,
    ADD COLUMN assignment_poll_config_id integer
        CONSTRAINT unique_meeting_assignment_poll_config_id UNIQUE DEFERRABLE,
    ADD COLUMN motion_poll_config_id integer
        CONSTRAINT unique_meeting_motion_poll_config_id UNIQUE DEFERRABLE,
    ADD COLUMN topic_poll_config_id integer
        CONSTRAINT unique_meeting_topic_poll_config_id UNIQUE DEFERRABLE;

ALTER TABLE poll_t
    ADD COLUMN config_id varchar(100),
    ADD COLUMN config_id_poll_config_approval_id integer
        CONSTRAINT unique_poll_config_id_poll_config_approval_id UNIQUE DEFERRABLE
        CONSTRAINT generated_always_as_poll_config_id_poll_config_approval_id GENERATED ALWAYS AS (CASE WHEN split_part(config_id, '/', 1) = 'poll_config_approval' THEN cast(split_part(config_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    ADD COLUMN config_id_poll_config_selection_id integer
        CONSTRAINT unique_poll_config_id_poll_config_selection_id UNIQUE DEFERRABLE
        CONSTRAINT generated_always_as_poll_config_id_poll_config_selection_id GENERATED ALWAYS AS (CASE WHEN split_part(config_id, '/', 1) = 'poll_config_selection' THEN cast(split_part(config_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    ADD COLUMN config_id_poll_config_rating_score_id integer
        CONSTRAINT unique_poll_config_id_poll_config_rating_score_id UNIQUE DEFERRABLE
        CONSTRAINT generated_always_as_poll_config_id_poll_config_rating_score_id GENERATED ALWAYS AS (CASE WHEN split_part(config_id, '/', 1) = 'poll_config_rating_score' THEN cast(split_part(config_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    ADD COLUMN config_id_poll_config_rating_approval_id integer
        CONSTRAINT unique_poll_config_id_poll_config_rating_approval_id UNIQUE DEFERRABLE
        CONSTRAINT generated_always_as_poll_config_id_poll_config_rating_ap5cb0e6b GENERATED ALWAYS AS (CASE WHEN split_part(config_id, '/', 1) = 'poll_config_rating_approval' THEN cast(split_part(config_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    ADD COLUMN config_id_poll_config_stv_scottish_id integer
        CONSTRAINT unique_poll_config_id_poll_config_stv_scottish_id UNIQUE DEFERRABLE
        CONSTRAINT generated_always_as_poll_config_id_poll_config_stv_scottish_id GENERATED ALWAYS AS (CASE WHEN split_part(config_id, '/', 1) = 'poll_config_stv_scottish' THEN cast(split_part(config_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    ADD CONSTRAINT valid_poll_config_id_part1 CHECK (split_part(config_id, '/', 1) IN ('poll_config_approval','poll_config_selection','poll_config_rating_score','poll_config_rating_approval','poll_config_stv_scottish')),
    ADD COLUMN visibility enum_poll_visibility,
    ADD COLUMN result text,
    ADD COLUMN published boolean
        CONSTRAINT default_poll_published DEFAULT False,
    ADD COLUMN allow_empty boolean
        CONSTRAINT default_poll_allow_empty DEFAULT False,
    ADD COLUMN allow_invalid boolean
        CONSTRAINT default_poll_allow_invalid DEFAULT False,
    ADD COLUMN allow_vote_split boolean
        CONSTRAINT default_poll_allow_vote_split DEFAULT False;

ALTER TABLE meeting_poll_setting_t ADD CONSTRAINT fk_meeting_poll_setting_t_meeting_id_meeting_t_id FOREIGN KEY(meeting_id) REFERENCES meeting_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_meeting_poll_setting_t_meeting_id ON meeting_poll_setting_t (meeting_id);


-- definition trigger prevent_updates for meeting_poll_setting.meeting_id
CREATE TRIGGER tr_constant_meeting_poll_setting_meeting_id BEFORE UPDATE OF meeting_id ON meeting_poll_setting_t
FOR EACH ROW EXECUTE FUNCTION prevent_updates('meeting_poll_setting', 'meeting_id');
-- notify trigger for meeting_poll_setting_t.meeting_id
CREATE TRIGGER tr_log_meeting_poll_setting_meeting_id AFTER INSERT OR UPDATE OF meeting_id OR DELETE ON meeting_poll_setting_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting', 'meeting_id', 'poll_setting_ids');
-- notify triggers for meeting_poll_setting_t fields
CREATE TRIGGER tr_log_meeting_poll_setting AFTER INSERT OR UPDATE OR DELETE ON meeting_poll_setting_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('meeting_poll_setting');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON meeting_poll_setting_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();

ALTER TABLE poll_ballot_t ADD CONSTRAINT fk_poll_ballot_t_poll_id_poll_t_id FOREIGN KEY(poll_id) REFERENCES poll_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_ballot_t_poll_id ON poll_ballot_t (poll_id);
ALTER TABLE poll_ballot_t ADD CONSTRAINT fk_poll_ballot_t_poll_ballot_user_id_poll_ballot_user_t_id FOREIGN KEY(poll_ballot_user_id) REFERENCES poll_ballot_user_t(id) INITIALLY DEFERRED;


-- definition trigger prevent_updates for poll_ballot.weight
CREATE TRIGGER tr_constant_poll_ballot_weight BEFORE UPDATE OF weight ON poll_ballot_t
FOR EACH ROW EXECUTE FUNCTION prevent_updates('poll_ballot', 'weight');

-- definition trigger prevent_updates for poll_ballot.poll_id
CREATE TRIGGER tr_constant_poll_ballot_poll_id BEFORE UPDATE OF poll_id ON poll_ballot_t
FOR EACH ROW EXECUTE FUNCTION prevent_updates('poll_ballot', 'poll_id');
-- notify trigger for poll_ballot_t.poll_id
CREATE TRIGGER tr_log_poll_ballot_poll_id AFTER INSERT OR UPDATE OF poll_id OR DELETE ON poll_ballot_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll', 'poll_id', 'ballot_ids');

CREATE CONSTRAINT TRIGGER equal_poll_id_on_poll_ballot_poll_ballot_user_id AFTER INSERT OR UPDATE OF poll_ballot_user_id ON poll_ballot_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals('poll_ballot', 'poll_ballot_user', 'poll_ballot_user_id', 'poll_id', FALSE);
CREATE CONSTRAINT TRIGGER equal_poll_id_on_poll_ballot_user_poll_ballot_id AFTER INSERT ON poll_ballot_user_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals('poll_ballot', 'poll_ballot_user', 'poll_ballot_user_id', 'poll_id', TRUE);

-- notify trigger for poll_ballot_t.poll_ballot_user_id
CREATE TRIGGER tr_log_poll_ballot_poll_ballot_user_id AFTER INSERT OR UPDATE OF poll_ballot_user_id OR DELETE ON poll_ballot_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll_ballot_user', 'poll_ballot_user_id', 'poll_ballot_id');
-- notify triggers for poll_ballot_t fields
CREATE TRIGGER tr_log_poll_ballot AFTER INSERT OR UPDATE OR DELETE ON poll_ballot_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_ballot');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_ballot_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();

ALTER TABLE poll_ballot_user_t ADD CONSTRAINT fk_poll_ballot_user_t_poll_id_poll_t_id FOREIGN KEY(poll_id) REFERENCES poll_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_ballot_user_t_poll_id ON poll_ballot_user_t (poll_id);
ALTER TABLE poll_ballot_user_t ADD CONSTRAINT fk_poll_ballot_user_t_acting_meeting_user_id_meeting_user_t_id FOREIGN KEY(acting_meeting_user_id) REFERENCES meeting_user_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_ballot_user_t_acting_meeting_user_id ON poll_ballot_user_t (acting_meeting_user_id);
ALTER TABLE poll_ballot_user_t ADD CONSTRAINT fk_poll_ballot_user_t_represented_meeting_user_id_meetin7f0c82a FOREIGN KEY(represented_meeting_user_id) REFERENCES meeting_user_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_ballot_user_t_represented_meeting_user_id ON poll_ballot_user_t (represented_meeting_user_id);


-- definition trigger prevent_updates for poll_ballot_user.poll_id
CREATE TRIGGER tr_constant_poll_ballot_user_poll_id BEFORE UPDATE OF poll_id ON poll_ballot_user_t
FOR EACH ROW EXECUTE FUNCTION prevent_updates('poll_ballot_user', 'poll_id');
-- notify trigger for poll_ballot_user_t.poll_id
CREATE TRIGGER tr_log_poll_ballot_user_poll_id AFTER INSERT OR UPDATE OF poll_id OR DELETE ON poll_ballot_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll', 'poll_id', 'ballot_user_ids');
-- notify trigger for poll_ballot_user_t.acting_meeting_user_id
CREATE TRIGGER tr_log_poll_ballot_user_acting_meeting_user_id AFTER INSERT OR UPDATE OF acting_meeting_user_id OR DELETE ON poll_ballot_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_user', 'acting_meeting_user_id', 'acting_ballot_ids');
-- notify trigger for poll_ballot_user_t.represented_meeting_user_id
CREATE TRIGGER tr_log_poll_ballot_user_represented_meeting_user_id AFTER INSERT OR UPDATE OF represented_meeting_user_id OR DELETE ON poll_ballot_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_user', 'represented_meeting_user_id', 'represented_ballot_ids');
-- notify triggers for poll_ballot_user_t fields
CREATE TRIGGER tr_log_poll_ballot_user AFTER INSERT OR UPDATE OR DELETE ON poll_ballot_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_ballot_user');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_ballot_user_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();


-- definition trigger not null for poll_config_approval.poll_id against poll.config_id_poll_config_approval_id
CREATE CONSTRAINT TRIGGER tr_i_not_null_poll_config_approval_poll_id AFTER INSERT ON poll_config_approval_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_approval', 'poll_id');

CREATE CONSTRAINT TRIGGER tr_ud_not_null_poll_config_approval_poll_id AFTER UPDATE OF config_id_poll_config_approval_id OR DELETE ON poll_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_approval', 'poll_id', 'poll', 'config_id_poll_config_approval_id');
-- notify triggers for poll_config_approval_t fields
CREATE TRIGGER tr_log_poll_config_approval AFTER INSERT OR UPDATE OR DELETE ON poll_config_approval_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_config_approval');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_config_approval_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();


-- definition trigger not null for poll_config_rating_approval.poll_id against poll.config_id_poll_config_rating_approval_id
CREATE CONSTRAINT TRIGGER tr_i_not_null_poll_config_rating_approval_poll_id AFTER INSERT ON poll_config_rating_approval_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_rating_approval', 'poll_id');

CREATE CONSTRAINT TRIGGER tr_ud_not_null_poll_config_rating_approval_poll_id AFTER UPDATE OF config_id_poll_config_rating_approval_id OR DELETE ON poll_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_rating_approval', 'poll_id', 'poll', 'config_id_poll_config_rating_approval_id');
-- notify triggers for poll_config_rating_approval_t fields
CREATE TRIGGER tr_log_poll_config_rating_approval AFTER INSERT OR UPDATE OR DELETE ON poll_config_rating_approval_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_config_rating_approval');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_config_rating_approval_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();


-- definition trigger not null for poll_config_rating_score.poll_id against poll.config_id_poll_config_rating_score_id
CREATE CONSTRAINT TRIGGER tr_i_not_null_poll_config_rating_score_poll_id AFTER INSERT ON poll_config_rating_score_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_rating_score', 'poll_id');

CREATE CONSTRAINT TRIGGER tr_ud_not_null_poll_config_rating_score_poll_id AFTER UPDATE OF config_id_poll_config_rating_score_id OR DELETE ON poll_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_rating_score', 'poll_id', 'poll', 'config_id_poll_config_rating_score_id');
-- notify triggers for poll_config_rating_score_t fields
CREATE TRIGGER tr_log_poll_config_rating_score AFTER INSERT OR UPDATE OR DELETE ON poll_config_rating_score_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_config_rating_score');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_config_rating_score_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();


-- definition trigger not null for poll_config_selection.poll_id against poll.config_id_poll_config_selection_id
CREATE CONSTRAINT TRIGGER tr_i_not_null_poll_config_selection_poll_id AFTER INSERT ON poll_config_selection_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_selection', 'poll_id');

CREATE CONSTRAINT TRIGGER tr_ud_not_null_poll_config_selection_poll_id AFTER UPDATE OF config_id_poll_config_selection_id OR DELETE ON poll_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_selection', 'poll_id', 'poll', 'config_id_poll_config_selection_id');
-- notify triggers for poll_config_selection_t fields
CREATE TRIGGER tr_log_poll_config_selection AFTER INSERT OR UPDATE OR DELETE ON poll_config_selection_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_config_selection');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_config_selection_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();


-- definition trigger not null for poll_config_stv_scottish.poll_id against poll.config_id_poll_config_stv_scottish_id
CREATE CONSTRAINT TRIGGER tr_i_not_null_poll_config_stv_scottish_poll_id AFTER INSERT ON poll_config_stv_scottish_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_stv_scottish', 'poll_id');

CREATE CONSTRAINT TRIGGER tr_ud_not_null_poll_config_stv_scottish_poll_id AFTER UPDATE OF config_id_poll_config_stv_scottish_id OR DELETE ON poll_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_not_null_for_1_1('poll_config_stv_scottish', 'poll_id', 'poll', 'config_id_poll_config_stv_scottish_id');
-- notify triggers for poll_config_stv_scottish_t fields
CREATE TRIGGER tr_log_poll_config_stv_scottish AFTER INSERT OR UPDATE OR DELETE ON poll_config_stv_scottish_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_config_stv_scottish');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_config_stv_scottish_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();

ALTER TABLE poll_entitled_user_t ADD CONSTRAINT fk_poll_entitled_user_t_poll_id_poll_t_id FOREIGN KEY(poll_id) REFERENCES poll_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_entitled_user_t_poll_id ON poll_entitled_user_t (poll_id);
ALTER TABLE poll_entitled_user_t ADD CONSTRAINT fk_poll_entitled_user_t_meeting_user_id_meeting_user_t_id FOREIGN KEY(meeting_user_id) REFERENCES meeting_user_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_entitled_user_t_meeting_user_id ON poll_entitled_user_t (meeting_user_id);
ALTER TABLE poll_entitled_user_t ADD CONSTRAINT fk_poll_entitled_user_t_delegated_meeting_user_id_meetina8ab600 FOREIGN KEY(delegated_meeting_user_id) REFERENCES meeting_user_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_entitled_user_t_delegated_meeting_user_id ON poll_entitled_user_t (delegated_meeting_user_id);


-- definition trigger prevent_updates for poll_entitled_user.poll_id
CREATE TRIGGER tr_constant_poll_entitled_user_poll_id BEFORE UPDATE OF poll_id ON poll_entitled_user_t
FOR EACH ROW EXECUTE FUNCTION prevent_updates('poll_entitled_user', 'poll_id');
-- notify trigger for poll_entitled_user_t.poll_id
CREATE TRIGGER tr_log_poll_entitled_user_poll_id AFTER INSERT OR UPDATE OF poll_id OR DELETE ON poll_entitled_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll', 'poll_id', 'entitled_user_ids');
-- notify trigger for poll_entitled_user_t.meeting_user_id
CREATE TRIGGER tr_log_poll_entitled_user_meeting_user_id AFTER INSERT OR UPDATE OF meeting_user_id OR DELETE ON poll_entitled_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_user', 'meeting_user_id', 'poll_entitled_user_ids');
-- notify trigger for poll_entitled_user_t.delegated_meeting_user_id
CREATE TRIGGER tr_log_poll_entitled_user_delegated_meeting_user_id AFTER INSERT OR UPDATE OF delegated_meeting_user_id OR DELETE ON poll_entitled_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_user', 'delegated_meeting_user_id', 'poll_delegated_entitled_user_ids');
-- notify triggers for poll_entitled_user_t fields
CREATE TRIGGER tr_log_poll_entitled_user AFTER INSERT OR UPDATE OR DELETE ON poll_entitled_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_entitled_user');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_entitled_user_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();

ALTER TABLE poll_option_t ADD CONSTRAINT fk_poll_option_t_poll_id_poll_t_id FOREIGN KEY(poll_id) REFERENCES poll_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_option_t_poll_id ON poll_option_t (poll_id);
ALTER TABLE poll_option_t ADD CONSTRAINT fk_poll_option_t_content_object_id_meeting_user_id_meeti29ea351 FOREIGN KEY(content_object_id_meeting_user_id) REFERENCES meeting_user_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_option_t_content_object_id_meeting_user_id ON poll_option_t (content_object_id_meeting_user_id);
ALTER TABLE poll_option_t ADD CONSTRAINT fk_poll_option_t_content_object_id_user_id_user_t_id FOREIGN KEY(content_object_id_user_id) REFERENCES user_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_poll_option_t_content_object_id_user_id ON poll_option_t (content_object_id_user_id);


-- definition trigger prevent_updates for poll_option.poll_id
CREATE TRIGGER tr_constant_poll_option_poll_id BEFORE UPDATE OF poll_id ON poll_option_t
FOR EACH ROW EXECUTE FUNCTION prevent_updates('poll_option', 'poll_id');
-- notify trigger for poll_option_t.poll_id
CREATE TRIGGER tr_log_poll_option_poll_id AFTER INSERT OR UPDATE OF poll_id OR DELETE ON poll_option_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll', 'poll_id', 'option_ids');

-- notify trigger for poll_option_t.content_object_id_meeting_user_id
CREATE TRIGGER tr_log_meeting_user_content_object_id_meeting_user_id AFTER INSERT OR UPDATE OF content_object_id_meeting_user_id OR DELETE ON poll_option_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_user','content_object_id_meeting_user_id','poll_option_ids');

-- notify trigger for poll_option_t.content_object_id_user_id
CREATE TRIGGER tr_log_user_content_object_id_user_id AFTER INSERT OR UPDATE OF content_object_id_user_id OR DELETE ON poll_option_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('user','content_object_id_user_id','poll_option_ids');
-- notify triggers for poll_option_t fields
CREATE TRIGGER tr_log_poll_option AFTER INSERT OR UPDATE OR DELETE ON poll_option_t
FOR EACH ROW EXECUTE FUNCTION log_modified_models('poll_option');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON poll_option_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();


CREATE TABLE nm_group_uimpsi_meeting_poll_setting_t (
    group_id integer
        CONSTRAINT required_nm_group_uimpsi_meeting_poll_setting_t_group_id NOT NULL
        CONSTRAINT fk_nm_group_uimpsi_meeting_poll_setting_t_group_id_group_t_id REFERENCES group_t (id)
        ON DELETE CASCADE
        INITIALLY DEFERRED,
    meeting_poll_setting_id integer
        CONSTRAINT required_nm_group_uimpsi_meeting_poll_setting_t_meeting_734e9b0 NOT NULL
        CONSTRAINT fk_nm_group_uimpsi_meeting_poll_setting_t_meeting_poll_s90f9112 REFERENCES meeting_poll_setting_t (id)
        ON DELETE CASCADE
        INITIALLY DEFERRED,
    CONSTRAINT pk_nm_group_uimpsi_meeting_poll_setting_t PRIMARY KEY (group_id, meeting_poll_setting_id)
);
CREATE INDEX idx_nm_group_uimpsi_meeting_poll_setting_t_group_id ON nm_group_uimpsi_meeting_poll_setting_t (group_id);
CREATE INDEX idx_nm_group_uimpsi_meeting_poll_setting_t_meeting_poll_f22a8ca ON nm_group_uimpsi_meeting_poll_setting_t (meeting_poll_setting_id);

CREATE CONSTRAINT TRIGGER equal_meeting_id_on_group_used_in_meeting_poll_setting_ids AFTER INSERT ON group_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals_multi('nm_group_uimpsi_meeting_poll_setting_t', 'group_id', 'group', 'meeting_poll_setting_id', 'meeting_poll_setting', 'meeting_id', 'used_in_meeting_poll_setting_ids');
CREATE CONSTRAINT TRIGGER equal_meeting_id_on_meeting_poll_setting_group_ids AFTER INSERT ON meeting_poll_setting_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals_multi('nm_group_uimpsi_meeting_poll_setting_t', 'meeting_poll_setting_id', 'meeting_poll_setting', 'group_id', 'group', 'meeting_id', 'group_ids');
CREATE CONSTRAINT TRIGGER equal_meeting_id_on_group_used_in_meeting_poll_setting_i19e9c4e AFTER INSERT ON nm_group_uimpsi_meeting_poll_setting_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals_intermediate('group_id', 'group', 'meeting_poll_setting_id', 'meeting_poll_setting', 'meeting_id', 'used_in_meeting_poll_setting_ids');



-- notify triggers for group.used_in_meeting_poll_setting_ids and meeting_poll_setting.group_ids
CREATE TRIGGER tr_log_nm_group_uimpsi_meeting_poll_setting AFTER INSERT OR UPDATE OR DELETE ON nm_group_uimpsi_meeting_poll_setting_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('group','group_id','used_in_meeting_poll_setting_ids','meeting_poll_setting','meeting_poll_setting_id','group_ids');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON nm_group_uimpsi_meeting_poll_setting_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();
ALTER TABLE meeting_t ADD CONSTRAINT fk_meeting_t_assignment_poll_config_id_meeting_poll_sett903ddfc FOREIGN KEY(assignment_poll_config_id) REFERENCES meeting_poll_setting_t(id) INITIALLY DEFERRED;
-- notify trigger for meeting_t.assignment_poll_config_id
CREATE TRIGGER tr_log_meeting_assignment_poll_config_id AFTER INSERT OR UPDATE OF assignment_poll_config_id OR DELETE ON meeting_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_poll_setting', 'assignment_poll_config_id', 'used_as_assignment_poll_config_in_meeting_id');
ALTER TABLE meeting_t ADD CONSTRAINT fk_meeting_t_motion_poll_config_id_meeting_poll_setting_t_id FOREIGN KEY(motion_poll_config_id) REFERENCES meeting_poll_setting_t(id) INITIALLY DEFERRED;
-- notify trigger for meeting_t.motion_poll_config_id
CREATE TRIGGER tr_log_meeting_motion_poll_config_id AFTER INSERT OR UPDATE OF motion_poll_config_id OR DELETE ON meeting_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_poll_setting', 'motion_poll_config_id', 'used_as_motion_poll_config_in_meeting_id');
ALTER TABLE meeting_t ADD CONSTRAINT fk_meeting_t_topic_poll_config_id_meeting_poll_setting_t_id FOREIGN KEY(topic_poll_config_id) REFERENCES meeting_poll_setting_t(id) INITIALLY DEFERRED;
-- notify trigger for meeting_t.topic_poll_config_id
CREATE TRIGGER tr_log_meeting_topic_poll_config_id AFTER INSERT OR UPDATE OF topic_poll_config_id OR DELETE ON meeting_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_poll_setting', 'topic_poll_config_id', 'used_as_topic_poll_config_in_meeting_id');

CREATE TABLE nm_meeting_user_vote_delegated_to_ids_meeting_user_t (
    vote_delegations_from_id integer
        CONSTRAINT required_nm_meeting_user_vote_delegated_to_ids_meeting_u2c2dede NOT NULL
        CONSTRAINT fk_nm_meeting_user_vote_delegated_to_ids_meeting_user_t_3faa0ec REFERENCES meeting_user_t (id)
        ON DELETE CASCADE
        INITIALLY DEFERRED,
    vote_delegated_to_id integer
        CONSTRAINT required_nm_meeting_user_vote_delegated_to_ids_meeting_ueb04d5e NOT NULL
        CONSTRAINT fk_nm_meeting_user_vote_delegated_to_ids_meeting_user_t_d8197d4 REFERENCES meeting_user_t (id)
        ON DELETE CASCADE
        INITIALLY DEFERRED,
    CONSTRAINT pk_nm_meeting_user_vote_delegated_to_ids_meeting_user_t PRIMARY KEY (vote_delegations_from_id, vote_delegated_to_id)
);
CREATE INDEX idx_nm_meeting_user_vote_delegated_to_ids_meeting_user_tee86852 ON nm_meeting_user_vote_delegated_to_ids_meeting_user_t (vote_delegations_from_id);
CREATE INDEX idx_nm_meeting_user_vote_delegated_to_ids_meeting_user_t54a80eb ON nm_meeting_user_vote_delegated_to_ids_meeting_user_t (vote_delegated_to_id);

CREATE CONSTRAINT TRIGGER equal_meeting_id_on_meeting_user_vote_delegated_to_ids AFTER INSERT ON meeting_user_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals_multi('nm_meeting_user_vote_delegated_to_ids_meeting_user_t', 'vote_delegations_from_id', 'meeting_user', 'vote_delegated_to_id', 'meeting_user', 'meeting_id', 'vote_delegated_to_ids');
CREATE CONSTRAINT TRIGGER equal_meeting_id_on_meeting_user_vote_delegations_from_ids AFTER INSERT ON meeting_user_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals_multi('nm_meeting_user_vote_delegated_to_ids_meeting_user_t', 'vote_delegated_to_id', 'meeting_user', 'vote_delegations_from_id', 'meeting_user', 'meeting_id', 'vote_delegations_from_ids');
CREATE CONSTRAINT TRIGGER equal_meeting_id_on_meeting_user_vote_delegated_to_ids_i292762e AFTER INSERT ON nm_meeting_user_vote_delegated_to_ids_meeting_user_t INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION check_equals_intermediate('vote_delegations_from_id', 'meeting_user', 'vote_delegated_to_id', 'meeting_user', 'meeting_id', 'vote_delegated_to_ids');



-- notify triggers for meeting_user.vote_delegated_to_ids and meeting_user.vote_delegations_from_ids
CREATE TRIGGER tr_log_nm_meeting_user_vote_delegated_to_ids_meeting_user AFTER INSERT OR UPDATE OR DELETE ON nm_meeting_user_vote_delegated_to_ids_meeting_user_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('meeting_user','vote_delegations_from_id','vote_delegated_to_ids','meeting_user','vote_delegated_to_id','vote_delegations_from_ids');
CREATE CONSTRAINT TRIGGER notify_transaction_end AFTER INSERT OR UPDATE OR DELETE ON nm_meeting_user_vote_delegated_to_ids_meeting_user_t
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION notify_transaction_end();
ALTER TABLE poll_t ADD CONSTRAINT fk_poll_t_config_id_poll_config_approval_id_poll_config_f74c82e FOREIGN KEY(config_id_poll_config_approval_id) REFERENCES poll_config_approval_t(id) INITIALLY DEFERRED;
ALTER TABLE poll_t ADD CONSTRAINT fk_poll_t_config_id_poll_config_selection_id_poll_config65f401f FOREIGN KEY(config_id_poll_config_selection_id) REFERENCES poll_config_selection_t(id) INITIALLY DEFERRED;
ALTER TABLE poll_t ADD CONSTRAINT fk_poll_t_config_id_poll_config_rating_score_id_poll_conff3b6f0 FOREIGN KEY(config_id_poll_config_rating_score_id) REFERENCES poll_config_rating_score_t(id) INITIALLY DEFERRED;
ALTER TABLE poll_t ADD CONSTRAINT fk_poll_t_config_id_poll_config_rating_approval_id_poll_6ff58a7 FOREIGN KEY(config_id_poll_config_rating_approval_id) REFERENCES poll_config_rating_approval_t(id) INITIALLY DEFERRED;
ALTER TABLE poll_t ADD CONSTRAINT fk_poll_t_config_id_poll_config_stv_scottish_id_poll_con0ff7fb4 FOREIGN KEY(config_id_poll_config_stv_scottish_id) REFERENCES poll_config_stv_scottish_t(id) INITIALLY DEFERRED;

-- notify trigger for poll_t.config_id_poll_config_approval_id
CREATE TRIGGER tr_log_poll_config_approval_config_id_poll_config_approval_id AFTER INSERT OR UPDATE OF config_id_poll_config_approval_id OR DELETE ON poll_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll_config_approval','config_id_poll_config_approval_id','poll_id');

-- notify trigger for poll_t.config_id_poll_config_selection_id
CREATE TRIGGER tr_log_poll_config_selection_config_id_poll_config_selection_id AFTER INSERT OR UPDATE OF config_id_poll_config_selection_id OR DELETE ON poll_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll_config_selection','config_id_poll_config_selection_id','poll_id');

-- notify trigger for poll_t.config_id_poll_config_rating_score_id
CREATE TRIGGER tr_log_poll_config_rating_score_config_id_poll_config_raf40fad3 AFTER INSERT OR UPDATE OF config_id_poll_config_rating_score_id OR DELETE ON poll_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll_config_rating_score','config_id_poll_config_rating_score_id','poll_id');

-- notify trigger for poll_t.config_id_poll_config_rating_approval_id
CREATE TRIGGER tr_log_poll_config_rating_approval_config_id_poll_config405bbee AFTER INSERT OR UPDATE OF config_id_poll_config_rating_approval_id OR DELETE ON poll_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll_config_rating_approval','config_id_poll_config_rating_approval_id','poll_id');

-- notify trigger for poll_t.config_id_poll_config_stv_scottish_id
CREATE TRIGGER tr_log_poll_config_stv_scottish_config_id_poll_config_st0701463 AFTER INSERT OR UPDATE OF config_id_poll_config_stv_scottish_id OR DELETE ON poll_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('poll_config_stv_scottish','config_id_poll_config_stv_scottish_id','poll_id');
comment on column poll_t.result is 'Calculated result. The format depends on the value in poll/method. Can be manually set when visibility is set to manually.';
comment on column poll_t.published is 'If true, users can see the result.';
comment on column poll_t.allow_empty is 'If true, the vote service accepts empty ballots.';
comment on column poll_t.allow_invalid is 'If true, the vote service does not validate. This is always the case for secret polls.';
comment on column poll_t.allow_vote_split is 'If true, users can split there vote.';

-- EDIT SECTION --
ALTER TABLE history_entry_t DROP CONSTRAINT valid_history_entry_model_id_part1;
ALTER TABLE history_entry_t
    ADD COLUMN model_id_topic_id integer
        CONSTRAINT generated_always_as_history_entry_model_id_topic_id GENERATED ALWAYS AS (CASE WHEN split_part(model_id, '/', 1) = 'topic' THEN cast(split_part(model_id, '/', 2) AS INTEGER) ELSE null END) STORED,
    ADD CONSTRAINT valid_history_entry_model_id_part1 CHECK (split_part(model_id, '/', 1) IN ('assignment','motion','topic','user'));
ALTER TABLE history_entry_t ADD CONSTRAINT fk_history_entry_t_model_id_topic_id_topic_t_id FOREIGN KEY(model_id_topic_id) REFERENCES topic_t(id) INITIALLY DEFERRED;
CREATE INDEX idx_history_entry_t_model_id_topic_id ON history_entry_t (model_id_topic_id);


-- notify trigger for history_entry_t.model_id_topic_id
CREATE TRIGGER tr_log_topic_model_id_topic_id AFTER INSERT OR UPDATE OF model_id_topic_id OR DELETE ON history_entry_t
FOR EACH ROW EXECUTE FUNCTION log_modified_related_models('topic','model_id_topic_id','history_entry_ids');

ALTER TABLE poll_t ALTER COLUMN state TYPE text;
ALTER TABLE poll_t ALTER COLUMN state DROP DEFAULT;
DROP TYPE enum_poll_state;
CREATE TYPE enum_poll_state AS ENUM ('created', 'started', 'finished');


-- VIEWS UPDATE SECTION --
DROP VIEW "agenda_item";

CREATE VIEW "agenda_item" AS SELECT *,
array(select ai.id from agenda_item_t ai where ai.parent_id = a.id ORDER BY ai.id) as child_ids,
array(select g.tag_id from gm_tag_tagged_ids_t g where g.tagged_id_agenda_item_id = a.id ORDER BY g.tag_id) as tag_ids,
array(select p.id from projection_t p where p.content_object_id_agenda_item_id = a.id ORDER BY p.id) as projection_ids
FROM agenda_item_t a;


DROP VIEW "assignment";

CREATE VIEW "assignment" AS SELECT *,
array(select ac.id from assignment_candidate_t ac where ac.assignment_id = a.id ORDER BY ac.id) as candidate_ids,
array(select p.id from poll_t p where p.content_object_id_assignment_id = a.id ORDER BY p.id) as poll_ids,
(select ai.id from agenda_item_t ai where ai.content_object_id_assignment_id = a.id) as agenda_item_id,
(select l.id from list_of_speakers_t l where l.content_object_id_assignment_id = a.id) as list_of_speakers_id,
array(select g.tag_id from gm_tag_tagged_ids_t g where g.tagged_id_assignment_id = a.id ORDER BY g.tag_id) as tag_ids,
array(select g.meeting_mediafile_id from gm_meeting_mediafile_attachment_ids_t g where g.attachment_id_assignment_id = a.id ORDER BY g.meeting_mediafile_id) as attachment_meeting_mediafile_ids,
array(select p.id from projection_t p where p.content_object_id_assignment_id = a.id ORDER BY p.id) as projection_ids,
array(select h.id from history_entry_t h where h.model_id_assignment_id = a.id ORDER BY h.id) as history_entry_ids
FROM assignment_t a;


DROP VIEW "chat_group";

CREATE VIEW "chat_group" AS SELECT *,
array(select cm.id from chat_message_t cm where cm.chat_group_id = c.id ORDER BY cm.id) as chat_message_ids,
array(select n.group_id from nm_chat_group_read_group_ids_group_t n where n.chat_group_id = c.id ORDER BY n.group_id) as read_group_ids,
array(select n.group_id from nm_chat_group_write_group_ids_group_t n where n.chat_group_id = c.id ORDER BY n.group_id) as write_group_ids
FROM chat_group_t c;


DROP VIEW "committee";

CREATE VIEW "committee" AS SELECT *,
array(select m.id from meeting_t m where m.committee_id = c.id ORDER BY m.id) as meeting_ids,
ARRAY(
  SELECT user_id
  FROM (
    -- Select user_ids from committees meetings
    SELECT mu.user_id
    FROM meeting_t AS m
    INNER JOIN meeting_user_t AS mu ON mu.meeting_id = m.id
    WHERE m.committee_id = c.id

    UNION

    -- Select user_ids from committee managers
    SELECT cmu.user_id
    FROM nm_committee_manager_ids_user_t cmu
    WHERE cmu.committee_id = c.id

    UNION

    -- Select user_id from home committees
    SELECT u.id
    FROM user_t u
    WHERE u.home_committee_id = c.id
  ) _
  ORDER BY user_id
) AS user_ids,
array(select n.user_id from nm_committee_manager_ids_user_t n where n.committee_id = c.id ORDER BY n.user_id) as manager_ids,
array(select ct.id from committee_t ct where ct.parent_id = c.id ORDER BY ct.id) as child_ids,
array(select n.all_parent_id from nm_committee_all_child_ids_committee_t n where n.all_child_id = c.id ORDER BY n.all_parent_id) as all_parent_ids,
array(select n.all_child_id from nm_committee_all_child_ids_committee_t n where n.all_parent_id = c.id ORDER BY n.all_child_id) as all_child_ids,
array(select u.id from user_t u where u.home_committee_id = c.id ORDER BY u.id) as native_user_ids,
array(select n.forward_to_committee_id from nm_committee_forward_to_committee_ids_committee_t n where n.receive_forwardings_from_committee_id = c.id ORDER BY n.forward_to_committee_id) as forward_to_committee_ids,
array(select n.receive_forwardings_from_committee_id from nm_committee_forward_to_committee_ids_committee_t n where n.forward_to_committee_id = c.id ORDER BY n.receive_forwardings_from_committee_id) as receive_forwardings_from_committee_ids,
array(select g.organization_tag_id from gm_organization_tag_tagged_ids_t g where g.tagged_id_committee_id = c.id ORDER BY g.organization_tag_id) as organization_tag_ids
FROM committee_t c;

comment on column "committee".user_ids is 'Calculated field: All users which are in a group of a meeting, belonging to the committee or beeing manager of the committee';

DROP VIEW "gender";

CREATE VIEW "gender" AS SELECT *,
array(select u.id from user_t u where u.gender_id = g.id ORDER BY u.id) as user_ids
FROM gender_t g;


CREATE VIEW "group" AS SELECT *,
array(select n.meeting_user_id from nm_group_meeting_user_ids_meeting_user_t n where n.group_id = g.id ORDER BY n.meeting_user_id) as meeting_user_ids,
(select m.id from meeting_t m where m.default_group_id = g.id) as default_group_for_meeting_id,
(select m.id from meeting_t m where m.admin_group_id = g.id) as admin_group_for_meeting_id,
(select m.id from meeting_t m where m.anonymous_group_id = g.id) as anonymous_group_for_meeting_id,
array(select n.meeting_mediafile_id from nm_group_mmagi_meeting_mediafile_t n where n.group_id = g.id ORDER BY n.meeting_mediafile_id) as meeting_mediafile_access_group_ids,
array(select n.meeting_mediafile_id from nm_group_mmiagi_meeting_mediafile_t n where n.group_id = g.id ORDER BY n.meeting_mediafile_id) as meeting_mediafile_inherited_access_group_ids,
array(select n.motion_comment_section_id from nm_group_read_comment_section_ids_motion_comment_section_t n where n.group_id = g.id ORDER BY n.motion_comment_section_id) as read_comment_section_ids,
array(select n.motion_comment_section_id from nm_group_write_comment_section_ids_motion_comment_section_t n where n.group_id = g.id ORDER BY n.motion_comment_section_id) as write_comment_section_ids,
array(select n.chat_group_id from nm_chat_group_read_group_ids_group_t n where n.group_id = g.id ORDER BY n.chat_group_id) as read_chat_group_ids,
array(select n.chat_group_id from nm_chat_group_write_group_ids_group_t n where n.group_id = g.id ORDER BY n.chat_group_id) as write_chat_group_ids,
array(select n.poll_id from nm_group_poll_ids_poll_t n where n.group_id = g.id ORDER BY n.poll_id) as poll_ids,
array(select n.meeting_poll_setting_id from nm_group_uimpsi_meeting_poll_setting_t n where n.group_id = g.id ORDER BY n.meeting_poll_setting_id) as used_in_meeting_poll_setting_ids
FROM group_t g;

comment on column "group".meeting_mediafile_inherited_access_group_ids is 'Calculated field.';

DROP VIEW "history_position";

CREATE VIEW "history_position" AS SELECT *,
array(select he.id from history_entry_t he where he.position_id = h.id ORDER BY he.id) as entry_ids
FROM history_position_t h;

DROP VIEW "history_entry";

CREATE VIEW "history_entry" AS SELECT * FROM history_entry_t h;

DROP VIEW "idm_mapper";

CREATE VIEW "idm_mapper" AS SELECT *,
array(select ic.id from idm_condition_t ic where ic.mapper_id = i.id ORDER BY ic.id) as condition_ids,
array(select im.id from idm_mapping_t im where im.mapper_id = i.id ORDER BY im.id) as mapping_ids
FROM idm_mapper_t i;

DROP VIEW "list_of_speakers";

CREATE VIEW "list_of_speakers" AS SELECT *,
array(select s.id from speaker_t s where s.list_of_speakers_id = l.id ORDER BY s.id) as speaker_ids,
array(select s.id from structure_level_list_of_speakers_t s where s.list_of_speakers_id = l.id ORDER BY s.id) as structure_level_list_of_speakers_ids,
array(select p.id from projection_t p where p.content_object_id_list_of_speakers_id = l.id ORDER BY p.id) as projection_ids
FROM list_of_speakers_t l;


DROP VIEW "mediafile";

CREATE VIEW "mediafile" AS SELECT *,
array(select mt.id from mediafile_t mt where mt.parent_id = m.id ORDER BY mt.id) as child_ids,
array(select mm.id from meeting_mediafile_t mm where mm.mediafile_id = m.id ORDER BY mm.id) as meeting_mediafile_ids
FROM mediafile_t m;


CREATE VIEW "meeting" AS SELECT *,
array(select mu.id from meeting_user_t mu where mu.meeting_id = m.id ORDER BY mu.id) as meeting_user_ids,
array(select p.id from projector_t p where p.meeting_id = m.id ORDER BY p.id) as projector_ids,
array(select p.id from projection_t p where p.meeting_id = m.id ORDER BY p.id) as all_projection_ids,
array(select p.id from projector_message_t p where p.meeting_id = m.id ORDER BY p.id) as projector_message_ids,
array(select p.id from projector_countdown_t p where p.meeting_id = m.id ORDER BY p.id) as projector_countdown_ids,
array(select t.id from tag_t t where t.meeting_id = m.id ORDER BY t.id) as tag_ids,
array(select a.id from agenda_item_t a where a.meeting_id = m.id ORDER BY a.id) as agenda_item_ids,
array(select l.id from list_of_speakers_t l where l.meeting_id = m.id ORDER BY l.id) as list_of_speakers_ids,
array(select s.id from structure_level_list_of_speakers_t s where s.meeting_id = m.id ORDER BY s.id) as structure_level_list_of_speakers_ids,
array(select p.id from point_of_order_category_t p where p.meeting_id = m.id ORDER BY p.id) as point_of_order_category_ids,
array(select s.id from speaker_t s where s.meeting_id = m.id ORDER BY s.id) as speaker_ids,
array(select t.id from topic_t t where t.meeting_id = m.id ORDER BY t.id) as topic_ids,
array(select g.id from group_t g where g.meeting_id = m.id ORDER BY g.id) as group_ids,
array(select mm.id from meeting_mediafile_t mm where mm.meeting_id = m.id ORDER BY mm.id) as meeting_mediafile_ids,
array(select mt.id from mediafile_t mt where mt.owner_id_meeting_id = m.id ORDER BY mt.id) as mediafile_ids,
array(select mt.id from motion_t mt where mt.meeting_id = m.id ORDER BY mt.id) as motion_ids,
array(select mt.id from motion_t mt where mt.origin_meeting_id = m.id ORDER BY mt.id) as forwarded_motion_ids,
array(select mc.id from motion_comment_section_t mc where mc.meeting_id = m.id ORDER BY mc.id) as motion_comment_section_ids,
array(select mc.id from motion_category_t mc where mc.meeting_id = m.id ORDER BY mc.id) as motion_category_ids,
array(select mb.id from motion_block_t mb where mb.meeting_id = m.id ORDER BY mb.id) as motion_block_ids,
array(select mw.id from motion_workflow_t mw where mw.meeting_id = m.id ORDER BY mw.id) as motion_workflow_ids,
array(select mc.id from motion_comment_t mc where mc.meeting_id = m.id ORDER BY mc.id) as motion_comment_ids,
array(select ms.id from motion_submitter_t ms where ms.meeting_id = m.id ORDER BY ms.id) as motion_submitter_ids,
array(select ms.id from motion_supporter_t ms where ms.meeting_id = m.id ORDER BY ms.id) as motion_supporter_ids,
array(select me.id from motion_editor_t me where me.meeting_id = m.id ORDER BY me.id) as motion_editor_ids,
array(select mw.id from motion_working_group_speaker_t mw where mw.meeting_id = m.id ORDER BY mw.id) as motion_working_group_speaker_ids,
array(select mc.id from motion_change_recommendation_t mc where mc.meeting_id = m.id ORDER BY mc.id) as motion_change_recommendation_ids,
array(select ms.id from motion_state_t ms where ms.meeting_id = m.id ORDER BY ms.id) as motion_state_ids,
array(select p.id from poll_t p where p.meeting_id = m.id ORDER BY p.id) as poll_ids,
array(select mp.id from meeting_poll_setting_t mp where mp.meeting_id = m.id ORDER BY mp.id) as poll_setting_ids,
array(select a.id from assignment_t a where a.meeting_id = m.id ORDER BY a.id) as assignment_ids,
array(select a.id from assignment_candidate_t a where a.meeting_id = m.id ORDER BY a.id) as assignment_candidate_ids,
array(select p.id from personal_note_t p where p.meeting_id = m.id ORDER BY p.id) as personal_note_ids,
array(select c.id from chat_group_t c where c.meeting_id = m.id ORDER BY c.id) as chat_group_ids,
array(select c.id from chat_message_t c where c.meeting_id = m.id ORDER BY c.id) as chat_message_ids,
array(select s.id from structure_level_t s where s.meeting_id = m.id ORDER BY s.id) as structure_level_ids,
(select c.id from committee_t c where c.default_meeting_id = m.id) as default_meeting_for_committee_id,
array(select g.organization_tag_id from gm_organization_tag_tagged_ids_t g where g.tagged_id_meeting_id = m.id ORDER BY g.organization_tag_id) as organization_tag_ids,
array(select n.user_id from nm_meeting_present_user_ids_user_t n where n.meeting_id = m.id ORDER BY n.user_id) as present_user_ids,
ARRAY(
  SELECT DISTINCT mu.user_id
  FROM meeting_user_t mu
  WHERE mu.meeting_id = m.id
  ORDER BY mu.user_id
) AS user_ids,
array(select p.id from projection_t p where p.content_object_id_meeting_id = m.id ORDER BY p.id) as projection_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_agenda_item_list_in_meeting_id = m.id ORDER BY p.id) as default_projector_agenda_item_list_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_topic_in_meeting_id = m.id ORDER BY p.id) as default_projector_topic_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_list_of_speakers_in_meeting_id = m.id ORDER BY p.id) as default_projector_list_of_speakers_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_current_los_in_meeting_id = m.id ORDER BY p.id) as default_projector_current_los_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_motion_in_meeting_id = m.id ORDER BY p.id) as default_projector_motion_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_amendment_in_meeting_id = m.id ORDER BY p.id) as default_projector_amendment_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_motion_block_in_meeting_id = m.id ORDER BY p.id) as default_projector_motion_block_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_assignment_in_meeting_id = m.id ORDER BY p.id) as default_projector_assignment_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_mediafile_in_meeting_id = m.id ORDER BY p.id) as default_projector_mediafile_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_message_in_meeting_id = m.id ORDER BY p.id) as default_projector_message_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_countdown_in_meeting_id = m.id ORDER BY p.id) as default_projector_countdown_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_assignment_poll_in_meeting_id = m.id ORDER BY p.id) as default_projector_assignment_poll_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_motion_poll_in_meeting_id = m.id ORDER BY p.id) as default_projector_motion_poll_ids,
array(select p.id from projector_t p where p.used_as_default_projector_for_topic_poll_in_meeting_id = m.id ORDER BY p.id) as default_projector_topic_poll_ids,
array(select h.id from history_entry_t h where h.meeting_id = m.id ORDER BY h.id) as relevant_history_entry_ids
FROM meeting_t m;

comment on column "meeting".user_ids is 'Calculated. All user ids from all users assigned to groups of this meeting.';

DROP VIEW "meeting_mediafile";

CREATE VIEW "meeting_mediafile" AS SELECT *,
array(select n.group_id from nm_group_mmiagi_meeting_mediafile_t n where n.meeting_mediafile_id = m.id ORDER BY n.group_id) as inherited_access_group_ids,
array(select n.group_id from nm_group_mmagi_meeting_mediafile_t n where n.meeting_mediafile_id = m.id ORDER BY n.group_id) as access_group_ids,
(select l.id from list_of_speakers_t l where l.content_object_id_meeting_mediafile_id = m.id) as list_of_speakers_id,
array(select p.id from projection_t p where p.content_object_id_meeting_mediafile_id = m.id ORDER BY p.id) as projection_ids,
array(select g.attachment_id from gm_meeting_mediafile_attachment_ids_t g where g.meeting_mediafile_id = m.id ORDER BY g.attachment_id) as attachment_ids,
(select m1.id from meeting_t m1 where m1.logo_projector_main_id = m.id) as used_as_logo_projector_main_in_meeting_id,
(select m1.id from meeting_t m1 where m1.logo_projector_header_id = m.id) as used_as_logo_projector_header_in_meeting_id,
(select m1.id from meeting_t m1 where m1.logo_web_header_id = m.id) as used_as_logo_web_header_in_meeting_id,
(select m1.id from meeting_t m1 where m1.logo_pdf_header_l_id = m.id) as used_as_logo_pdf_header_l_in_meeting_id,
(select m1.id from meeting_t m1 where m1.logo_pdf_header_r_id = m.id) as used_as_logo_pdf_header_r_in_meeting_id,
(select m1.id from meeting_t m1 where m1.logo_pdf_footer_l_id = m.id) as used_as_logo_pdf_footer_l_in_meeting_id,
(select m1.id from meeting_t m1 where m1.logo_pdf_footer_r_id = m.id) as used_as_logo_pdf_footer_r_in_meeting_id,
(select m1.id from meeting_t m1 where m1.logo_pdf_ballot_paper_id = m.id) as used_as_logo_pdf_ballot_paper_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_regular_id = m.id) as used_as_font_regular_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_italic_id = m.id) as used_as_font_italic_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_bold_id = m.id) as used_as_font_bold_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_bold_italic_id = m.id) as used_as_font_bold_italic_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_monospace_id = m.id) as used_as_font_monospace_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_chyron_speaker_name_id = m.id) as used_as_font_chyron_speaker_name_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_projector_h1_id = m.id) as used_as_font_projector_h1_in_meeting_id,
(select m1.id from meeting_t m1 where m1.font_projector_h2_id = m.id) as used_as_font_projector_h2_in_meeting_id
FROM meeting_mediafile_t m;

comment on column "meeting_mediafile".inherited_access_group_ids is 'Calculated in actions. Shows what access group permissions are actually relevant. Calculated as the intersection of this meeting_mediafiles access_group_ids and the related mediafiles potential parent mediafiles inherited_access_group_ids. If the parent has no meeting_mediafile for this meeting, its inherited access group is assumed to be the meetings admin group. If there is no parent, the inherited_access_group_ids is equal to the access_group_ids. If the access_group_ids are empty, the interpretations is that every group has access rights, therefore the parent inherited_access_group_ids are used as-is.';

CREATE VIEW "meeting_poll_setting" AS SELECT *,
array(select n.group_id from nm_group_uimpsi_meeting_poll_setting_t n where n.meeting_poll_setting_id = m.id ORDER BY n.group_id) as group_ids,
(select m1.id from meeting_t m1 where m1.assignment_poll_config_id = m.id) as used_as_assignment_poll_config_in_meeting_id,
(select m1.id from meeting_t m1 where m1.motion_poll_config_id = m.id) as used_as_motion_poll_config_in_meeting_id,
(select m1.id from meeting_t m1 where m1.topic_poll_config_id = m.id) as used_as_topic_poll_config_in_meeting_id
FROM meeting_poll_setting_t m;


CREATE VIEW "meeting_user" AS SELECT *,
array(select p.id from personal_note_t p where p.meeting_user_id = m.id ORDER BY p.id) as personal_note_ids,
array(select s.id from speaker_t s where s.meeting_user_id = m.id ORDER BY s.id) as speaker_ids,
array(select ms.id from motion_supporter_t ms where ms.meeting_user_id = m.id ORDER BY ms.id) as motion_supporter_ids,
array(select me.id from motion_editor_t me where me.meeting_user_id = m.id ORDER BY me.id) as motion_editor_ids,
array(select mw.id from motion_working_group_speaker_t mw where mw.meeting_user_id = m.id ORDER BY mw.id) as motion_working_group_speaker_ids,
array(select ms.id from motion_submitter_t ms where ms.meeting_user_id = m.id ORDER BY ms.id) as motion_submitter_ids,
array(select a.id from assignment_candidate_t a where a.meeting_user_id = m.id ORDER BY a.id) as assignment_candidate_ids,
array(select n.vote_delegated_to_id from nm_meeting_user_vote_delegated_to_ids_meeting_user_t n where n.vote_delegations_from_id = m.id ORDER BY n.vote_delegated_to_id) as vote_delegated_to_ids,
array(select n.vote_delegations_from_id from nm_meeting_user_vote_delegated_to_ids_meeting_user_t n where n.vote_delegated_to_id = m.id ORDER BY n.vote_delegations_from_id) as vote_delegations_from_ids,
array(select p.id from poll_option_t p where p.content_object_id_meeting_user_id = m.id ORDER BY p.id) as poll_option_ids,
array(select p.id from poll_ballot_user_t p where p.acting_meeting_user_id = m.id ORDER BY p.id) as acting_ballot_ids,
array(select p.id from poll_ballot_user_t p where p.represented_meeting_user_id = m.id ORDER BY p.id) as represented_ballot_ids,
array(select p.id from poll_entitled_user_t p where p.meeting_user_id = m.id ORDER BY p.id) as poll_entitled_user_ids,
array(select p.id from poll_entitled_user_t p where p.delegated_meeting_user_id = m.id ORDER BY p.id) as poll_delegated_entitled_user_ids,
array(select c.id from chat_message_t c where c.meeting_user_id = m.id ORDER BY c.id) as chat_message_ids,
array(select n.group_id from nm_group_meeting_user_ids_meeting_user_t n where n.meeting_user_id = m.id ORDER BY n.group_id) as group_ids,
array(select n.structure_level_id from nm_meeting_user_structure_level_ids_structure_level_t n where n.meeting_user_id = m.id ORDER BY n.structure_level_id) as structure_level_ids
FROM meeting_user_t m;


CREATE VIEW "motion" AS SELECT *,
array(select mt.id from motion_t mt where mt.lead_motion_id = m.id ORDER BY mt.id) as amendment_ids,
array(select mt.id from motion_t mt where mt.sort_parent_id = m.id ORDER BY mt.id) as sort_child_ids,
array(select mt.id from motion_t mt where mt.origin_id = m.id ORDER BY mt.id) as derived_motion_ids,
array(select n.all_origin_id from nm_motion_all_derived_motion_ids_motion_t n where n.all_derived_motion_id = m.id ORDER BY n.all_origin_id) as all_origin_ids,
array(select n.all_derived_motion_id from nm_motion_all_derived_motion_ids_motion_t n where n.all_origin_id = m.id ORDER BY n.all_derived_motion_id) as all_derived_motion_ids,
array_cat(array(select n.identical_motion_id_1 from nm_motion_identical_motion_ids_motion_t n where n.identical_motion_id_2 = m.id ORDER BY n.identical_motion_id_1), array(select n.identical_motion_id_2 from nm_motion_identical_motion_ids_motion_t n where n.identical_motion_id_1 = m.id ORDER BY n.identical_motion_id_2)) as identical_motion_ids,
array(select g.state_extension_reference_id from gm_motion_state_extension_reference_ids_t g where g.motion_id = m.id ORDER BY g.state_extension_reference_id) as state_extension_reference_ids,
array(select g.motion_id from gm_motion_state_extension_reference_ids_t g where g.state_extension_reference_id_motion_id = m.id ORDER BY g.motion_id) as referenced_in_motion_state_extension_ids,
array(select g.recommendation_extension_reference_id from gm_motion_recommendation_extension_reference_ids_t g where g.motion_id = m.id ORDER BY g.recommendation_extension_reference_id) as recommendation_extension_reference_ids,
array(select g.motion_id from gm_motion_recommendation_extension_reference_ids_t g where g.recommendation_extension_reference_id_motion_id = m.id ORDER BY g.motion_id) as referenced_in_motion_recommendation_extension_ids,
array(select ms.id from motion_submitter_t ms where ms.motion_id = m.id ORDER BY ms.id) as submitter_ids,
array(select ms.id from motion_supporter_t ms where ms.motion_id = m.id ORDER BY ms.id) as supporter_ids,
array(select me.id from motion_editor_t me where me.motion_id = m.id ORDER BY me.id) as editor_ids,
array(select mw.id from motion_working_group_speaker_t mw where mw.motion_id = m.id ORDER BY mw.id) as working_group_speaker_ids,
array(select p.id from poll_t p where p.content_object_id_motion_id = m.id ORDER BY p.id) as poll_ids,
array(select mc.id from motion_change_recommendation_t mc where mc.motion_id = m.id ORDER BY mc.id) as change_recommendation_ids,
array(select mc.id from motion_comment_t mc where mc.motion_id = m.id ORDER BY mc.id) as comment_ids,
(select a.id from agenda_item_t a where a.content_object_id_motion_id = m.id) as agenda_item_id,
(select l.id from list_of_speakers_t l where l.content_object_id_motion_id = m.id) as list_of_speakers_id,
array(select g.tag_id from gm_tag_tagged_ids_t g where g.tagged_id_motion_id = m.id ORDER BY g.tag_id) as tag_ids,
array(select g.meeting_mediafile_id from gm_meeting_mediafile_attachment_ids_t g where g.attachment_id_motion_id = m.id ORDER BY g.meeting_mediafile_id) as attachment_meeting_mediafile_ids,
array(select p.id from projection_t p where p.content_object_id_motion_id = m.id ORDER BY p.id) as projection_ids,
array(select p.id from personal_note_t p where p.content_object_id_motion_id = m.id ORDER BY p.id) as personal_note_ids,
array(select h.id from history_entry_t h where h.model_id_motion_id = m.id ORDER BY h.id) as history_entry_ids
FROM motion_t m;


DROP VIEW "motion_block";

CREATE VIEW "motion_block" AS SELECT *,
array(select mt.id from motion_t mt where mt.block_id = m.id ORDER BY mt.id) as motion_ids,
(select a.id from agenda_item_t a where a.content_object_id_motion_block_id = m.id) as agenda_item_id,
(select l.id from list_of_speakers_t l where l.content_object_id_motion_block_id = m.id) as list_of_speakers_id,
array(select p.id from projection_t p where p.content_object_id_motion_block_id = m.id ORDER BY p.id) as projection_ids
FROM motion_block_t m;


DROP VIEW "motion_category";

CREATE VIEW "motion_category" AS SELECT *,
array(select mc.id from motion_category_t mc where mc.parent_id = m.id ORDER BY mc.id) as child_ids,
array(select mt.id from motion_t mt where mt.category_id = m.id ORDER BY mt.id) as motion_ids
FROM motion_category_t m;


DROP VIEW "motion_comment_section";

CREATE VIEW "motion_comment_section" AS SELECT *,
array(select mc.id from motion_comment_t mc where mc.section_id = m.id ORDER BY mc.id) as comment_ids,
array(select n.group_id from nm_group_read_comment_section_ids_motion_comment_section_t n where n.motion_comment_section_id = m.id ORDER BY n.group_id) as read_group_ids,
array(select n.group_id from nm_group_write_comment_section_ids_motion_comment_section_t n where n.motion_comment_section_id = m.id ORDER BY n.group_id) as write_group_ids
FROM motion_comment_section_t m;


DROP VIEW "motion_state";

CREATE VIEW "motion_state" AS SELECT *,
array(select ms.id from motion_state_t ms where ms.submitter_withdraw_state_id = m.id ORDER BY ms.id) as submitter_withdraw_back_ids,
array(select n.next_state_id from nm_motion_state_next_state_ids_motion_state_t n where n.previous_state_id = m.id ORDER BY n.next_state_id) as next_state_ids,
array(select n.previous_state_id from nm_motion_state_next_state_ids_motion_state_t n where n.next_state_id = m.id ORDER BY n.previous_state_id) as previous_state_ids,
array(select mt.id from motion_t mt where mt.state_id = m.id ORDER BY mt.id) as motion_ids,
array(select mt.id from motion_t mt where mt.recommendation_id = m.id ORDER BY mt.id) as motion_recommendation_ids,
(select mw.id from motion_workflow_t mw where mw.first_state_id = m.id) as first_state_of_workflow_id
FROM motion_state_t m;


DROP VIEW "motion_workflow";

CREATE VIEW "motion_workflow" AS SELECT *,
array(select ms.id from motion_state_t ms where ms.workflow_id = m.id ORDER BY ms.id) as state_ids,
(select m1.id from meeting_t m1 where m1.motions_default_workflow_id = m.id) as default_workflow_meeting_id,
(select m1.id from meeting_t m1 where m1.motions_default_amendment_workflow_id = m.id) as default_amendment_workflow_meeting_id
FROM motion_workflow_t m;


DROP VIEW "organization";

CREATE VIEW "organization" AS SELECT *,
array(select g.id from gender_t g where g.organization_id = o.id ORDER BY g.id) as gender_ids,
array(select c.id from committee_t c where c.organization_id = o.id ORDER BY c.id) as committee_ids,
array(select m.id from meeting_t m where m.is_active_in_organization_id = o.id ORDER BY m.id) as active_meeting_ids,
array(select m.id from meeting_t m where m.is_archived_in_organization_id = o.id ORDER BY m.id) as archived_meeting_ids,
array(select m.id from meeting_t m where m.template_for_organization_id = o.id ORDER BY m.id) as template_meeting_ids,
array(select ot.id from organization_tag_t ot where ot.organization_id = o.id ORDER BY ot.id) as organization_tag_ids,
array(select t.id from theme_t t where t.organization_id = o.id ORDER BY t.id) as theme_ids,
array(select m.id from mediafile_t m where m.owner_id_organization_id = o.id ORDER BY m.id) as mediafile_ids,
array(select m.id from mediafile_t m where m.published_to_meetings_in_organization_id = o.id ORDER BY m.id) as published_mediafile_ids,
array(select u.id from user_t u where u.organization_id = o.id ORDER BY u.id) as user_ids
FROM organization_t o;


DROP VIEW "organization_tag";

CREATE VIEW "organization_tag" AS SELECT *,
array(select g.tagged_id from gm_organization_tag_tagged_ids_t g where g.organization_tag_id = o.id ORDER BY g.tagged_id) as tagged_ids
FROM organization_tag_t o;


DROP VIEW "point_of_order_category";

CREATE VIEW "point_of_order_category" AS SELECT *,
array(select s.id from speaker_t s where s.point_of_order_category_id = p.id ORDER BY s.id) as speaker_ids
FROM point_of_order_category_t p;


CREATE VIEW "poll" AS SELECT *,
array(select po.id from poll_option_t po where po.poll_id = p.id ORDER BY po.id) as option_ids,
array(select pb.id from poll_ballot_t pb where pb.poll_id = p.id ORDER BY pb.id) as ballot_ids,
array(select pb.id from poll_ballot_user_t pb where pb.poll_id = p.id ORDER BY pb.id) as ballot_user_ids,
array(select n.group_id from nm_group_poll_ids_poll_t n where n.poll_id = p.id ORDER BY n.group_id) as entitled_group_ids,
array(select pe.id from poll_entitled_user_t pe where pe.poll_id = p.id ORDER BY pe.id) as entitled_user_ids,
array(select pt.id from projection_t pt where pt.content_object_id_poll_id = p.id ORDER BY pt.id) as projection_ids
FROM poll_t p;


CREATE VIEW "poll_ballot" AS SELECT * FROM poll_ballot_t p;


CREATE VIEW "poll_ballot_user" AS SELECT *,
(select pb.id from poll_ballot_t pb where pb.poll_ballot_user_id = p.id) as poll_ballot_id
FROM poll_ballot_user_t p;


CREATE VIEW "poll_config_approval" AS SELECT *,
(select p1.id from poll_t p1 where p1.config_id_poll_config_approval_id = p.id) as poll_id
FROM poll_config_approval_t p;


CREATE VIEW "poll_config_rating_approval" AS SELECT *,
(select p1.id from poll_t p1 where p1.config_id_poll_config_rating_approval_id = p.id) as poll_id
FROM poll_config_rating_approval_t p;


CREATE VIEW "poll_config_rating_score" AS SELECT *,
(select p1.id from poll_t p1 where p1.config_id_poll_config_rating_score_id = p.id) as poll_id
FROM poll_config_rating_score_t p;


CREATE VIEW "poll_config_selection" AS SELECT *,
(select p1.id from poll_t p1 where p1.config_id_poll_config_selection_id = p.id) as poll_id
FROM poll_config_selection_t p;


CREATE VIEW "poll_config_stv_scottish" AS SELECT *,
(select p1.id from poll_t p1 where p1.config_id_poll_config_stv_scottish_id = p.id) as poll_id
FROM poll_config_stv_scottish_t p;


CREATE VIEW "poll_entitled_user" AS SELECT * FROM poll_entitled_user_t p;


CREATE VIEW "poll_option" AS SELECT * FROM poll_option_t p;


CREATE VIEW "projector" AS SELECT *,
array(select pt.id from projection_t pt where pt.current_projector_id = p.id ORDER BY pt.id) as current_projection_ids,
array(select pt.id from projection_t pt where pt.preview_projector_id = p.id ORDER BY pt.id) as preview_projection_ids,
array(select pt.id from projection_t pt where pt.history_projector_id = p.id ORDER BY pt.id) as history_projection_ids,
(select m.id from meeting_t m where m.reference_projector_id = p.id) as used_as_reference_projector_meeting_id
FROM projector_t p;


DROP VIEW "projector_countdown";

CREATE VIEW "projector_countdown" AS SELECT *,
array(select pt.id from projection_t pt where pt.content_object_id_projector_countdown_id = p.id ORDER BY pt.id) as projection_ids,
(select m.id from meeting_t m where m.list_of_speakers_countdown_id = p.id) as used_as_list_of_speakers_countdown_meeting_id,
(select m.id from meeting_t m where m.poll_countdown_id = p.id) as used_as_poll_countdown_meeting_id
FROM projector_countdown_t p;


DROP VIEW "projector_message";

CREATE VIEW "projector_message" AS SELECT *,
array(select pt.id from projection_t pt where pt.content_object_id_projector_message_id = p.id ORDER BY pt.id) as projection_ids
FROM projector_message_t p;


DROP VIEW "structure_level";

CREATE VIEW "structure_level" AS SELECT *,
array(select n.meeting_user_id from nm_meeting_user_structure_level_ids_structure_level_t n where n.structure_level_id = s.id ORDER BY n.meeting_user_id) as meeting_user_ids,
array(select sl.id from structure_level_list_of_speakers_t sl where sl.structure_level_id = s.id ORDER BY sl.id) as structure_level_list_of_speakers_ids
FROM structure_level_t s;


DROP VIEW "structure_level_list_of_speakers";

CREATE VIEW "structure_level_list_of_speakers" AS SELECT *,
array(select st.id from speaker_t st where st.structure_level_list_of_speakers_id = s.id ORDER BY st.id) as speaker_ids
FROM structure_level_list_of_speakers_t s;


DROP VIEW "tag";

CREATE VIEW "tag" AS SELECT *,
array(select g.tagged_id from gm_tag_tagged_ids_t g where g.tag_id = t.id ORDER BY g.tagged_id) as tagged_ids
FROM tag_t t;


DROP VIEW "topic";

CREATE VIEW "topic" AS SELECT *,
array(select g.meeting_mediafile_id from gm_meeting_mediafile_attachment_ids_t g where g.attachment_id_topic_id = t.id ORDER BY g.meeting_mediafile_id) as attachment_meeting_mediafile_ids,
(select a.id from agenda_item_t a where a.content_object_id_topic_id = t.id) as agenda_item_id,
(select l.id from list_of_speakers_t l where l.content_object_id_topic_id = t.id) as list_of_speakers_id,
array(select p.id from poll_t p where p.content_object_id_topic_id = t.id ORDER BY p.id) as poll_ids,
array(select p.id from projection_t p where p.content_object_id_topic_id = t.id ORDER BY p.id) as projection_ids,
array(select h.id from history_entry_t h where h.model_id_topic_id = t.id ORDER BY h.id) as history_entry_ids
FROM topic_t t;


CREATE VIEW "user" AS SELECT *,
array(select n.meeting_id from nm_meeting_present_user_ids_user_t n where n.user_id = u.id ORDER BY n.meeting_id) as is_present_in_meeting_ids,
ARRAY(
  SELECT ci.committee_id
  FROM (
    -- Select committee_ids from meetings the user is part of
    SELECT m.committee_id
    FROM meeting_user_t AS mu
    INNER JOIN meeting_t AS m ON m.id = mu.meeting_id
    WHERE mu.user_id = u.id

    UNION

    -- Select committee_ids from committee managers
    SELECT cmu.committee_id
    FROM nm_committee_manager_ids_user_t cmu
    WHERE cmu.user_id = u.id

    UNION

    -- Select home_committee_id from user
    SELECT u_hc.home_committee_id
    FROM user_t u_hc
    WHERE u_hc.home_committee_id IS NOT NULL AND u_hc.id = u.id
  ) AS ci
  ORDER BY ci.committee_id
) AS committee_ids,
array(select n.committee_id from nm_committee_manager_ids_user_t n where n.user_id = u.id ORDER BY n.committee_id) as committee_management_ids,
array(select m.id from meeting_user_t m where m.user_id = u.id ORDER BY m.id) as meeting_user_ids,
array(select p.id from poll_option_t p where p.content_object_id_user_id = u.id ORDER BY p.id) as poll_option_ids,
array(select h.id from history_position_t h where h.user_id = u.id ORDER BY h.id) as history_position_ids,
array(select h.id from history_entry_t h where h.model_id_user_id = u.id ORDER BY h.id) as history_entry_ids,
ARRAY(
  SELECT DISTINCT mu.meeting_id
  FROM meeting_user_t mu
  WHERE mu.user_id = u.id
  ORDER BY mu.meeting_id
) AS meeting_ids
FROM user_t u;

comment on column "user".committee_ids is 'Calculated field: Returns committee_ids, where the user is manager or member in a meeting';
comment on column "user".meeting_ids is 'Calculated. All ids from meetings calculated via meeting_user.';
