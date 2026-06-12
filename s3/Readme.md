## Create a Bucket
aws s3 mb s3://object-tags-fun-ab-524353--yy

## Upload file 
echo "Hello world" > hello.txt
aws s3 cp hello.txt s3://object-tags-fun-ab-524353--yy/hello.txt


## apply object tags to an existing object file
aws s3api put-object-tagging --bucket s3://object-tags-fun-ab-524353--yy --key hello.txt --tagging '{"TagSet": [{ "Key": "hello", "Value": "world" }]}'  

## clean up
aws s3 rm s3://object-tags-fun-ab-524353--yy/hello.txt

aws s3 rb s3://object-tags-fun-ab-524353--yy