//! Structured inputs cross one synchronous boundary. The caller owns both
//! inputs, Rust owns the reply until gear_reply_free, including error replies.
use serde::{de::DeserializeOwned, Serialize};

pub type Check<T> = Result<T, &'static str>;

pub fn parse<T: DeserializeOwned>(input: &[u8]) -> Check<T> {
    serde_json::from_slice(input).map_err(|_| "Invalid gear input")
}

pub fn encode<T: Serialize>(data: &T) -> Check<Vec<u8>> {
    serde_json::to_vec(data).map_err(|_| "Invalid gear output")
}

fn dispatch(op: u32, config: &[u8], data: &[u8]) -> Check<Vec<u8>> {
    match op {
        #[cfg(not(target_arch = "wasm32"))]
        1 => crate::auction::index(config, data),
        #[cfg(not(target_arch = "wasm32"))]
        2..=8 | 12..=17 | 19..=20 => crate::forever::equipment::dispatch(op, config, data),
        18 => crate::forever::equipment::admit(config, data),
        21..=22 => crate::fights::sets(op, config, data),
        9 => crate::calibration::slopes(config, data),
        10 => crate::curves::calibrate(config, data),
        11 => crate::curves::designs(config, data),
        _ => Err("Unknown gear operation"),
    }
}

/// # Safety
/// Both input buffers must be readable for their respective lengths. The
/// writable length word must be aligned, non-null and disjoint from both.
#[no_mangle]
pub unsafe extern "C" fn gear_exchange(
    op: u32,
    config: *const u8,
    config_len: usize,
    data: *const u8,
    data_len: usize,
    length: *mut usize,
) -> *mut u8 {
    if config.is_null()
        || data.is_null()
        || length.is_null()
        || config_len.max(data_len) > 256 * 1024 * 1024
    {
        return std::ptr::null_mut();
    }
    let result = std::panic::catch_unwind(|| unsafe {
        dispatch(
            op,
            std::slice::from_raw_parts(config, config_len),
            std::slice::from_raw_parts(data, data_len),
        )
    });
    let bytes = match result {
        Ok(Ok(reply)) => reply,
        Ok(Err(message)) => encode(&serde_json::json!({"error":message})).unwrap_or_default(),
        Err(_) => return std::ptr::null_mut(),
    };
    unsafe {
        length.write(bytes.len());
    }
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}

/// # Safety
/// Pass exactly one non-null result of gear_exchange and its returned length once.
#[no_mangle]
pub unsafe extern "C" fn gear_reply_free(p: *mut u8, n: usize) {
    drop(unsafe { Box::from_raw(std::ptr::slice_from_raw_parts_mut(p, n)) });
}
