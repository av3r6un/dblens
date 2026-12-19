-- Only the corruption test needs to modify an imported value.
GRANT CREATE, DROP, INDEX, INSERT, SELECT, UPDATE ON `dblenstest%`.* TO 'runner'@'%';

-- A separate metadata database for the release smoke test on the same server.
CREATE DATABASE dblens CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON `dblens`.* TO 'runner'@'%';
GRANT CREATE, DROP, INDEX, INSERT, SELECT ON `dblenssnap\_%`.* TO 'runner'@'%';
