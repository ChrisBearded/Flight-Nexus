def qr_image_png(value):
    import cv2
    matrix=cv2.QRCodeEncoder_create().encode(value)
    image=cv2.copyMakeBorder(matrix,4,4,4,4,cv2.BORDER_CONSTANT,value=255)
    image=cv2.resize(image,None,fx=6,fy=6,interpolation=cv2.INTER_NEAREST)
    ok,encoded=cv2.imencode(".png",image)
    if not ok:raise RuntimeError("Could not make pairing QR.")
    return encoded.tobytes()
