-- 紹介ページの記録。events には、個人が分かる情報を入れない
CREATE TABLE IF NOT EXISTS events (time TEXT NOT NULL, visitor TEXT NOT NULL, event TEXT NOT NULL, source TEXT NOT NULL, user_agent TEXT NOT NULL);
-- 登録。stopped_at は配信を止めた日時、invited_at は案内を送り終えた日時。visitor は、最初に登録したときの端末。選び直しの記録は、別の端末から送られても、この端末の行動として events に残す
CREATE TABLE IF NOT EXISTS signups (email TEXT PRIMARY KEY, choice TEXT NOT NULL, time TEXT NOT NULL, stopped_at TEXT, invited_at TEXT, stop_key TEXT NOT NULL UNIQUE, visitor TEXT NOT NULL);
-- 広告のメールへの同意の記録。書き換えず、足すだけにする。最後に送った日から3年残す
CREATE TABLE IF NOT EXISTS consents (email TEXT NOT NULL, consent_text TEXT NOT NULL, time TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hits (key TEXT PRIMARY KEY, day TEXT NOT NULL, count INTEGER NOT NULL);
