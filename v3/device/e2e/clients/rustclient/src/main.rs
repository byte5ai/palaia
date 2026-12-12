// GET with reqwest (blocking); argv[1] is the URL.
fn main() {
    let url = std::env::args().nth(1).expect("url");
    let key = std::env::var("HF_KEY").unwrap_or_default();
    println!("ENV HF_KEY={}", key);
    let client = reqwest::blocking::Client::new();
    match client.get(&url).header("Authorization", format!("Key {}", key)).send() {
        Ok(resp) => {
            println!("STATUS {}", resp.status().as_u16());
            match resp.text() {
                Ok(text) => println!("ANSWER {}", text),
                Err(e) => {
                    println!("ERROR reading the answer: {}", e);
                    std::process::exit(4);
                }
            }
        }
        Err(e) => {
            let mut msg = format!("{}", e);
            let mut src = std::error::Error::source(&e);
            while let Some(s) = src {
                msg.push_str(&format!(": {}", s));
                src = s.source();
            }
            println!("ERROR {}", msg);
            std::process::exit(3);
        }
    }
}
